"""The growth ledger renderer (tools/baseline_growth.py, #2179).

The ledger is derived content: it renders from the per-change
growth records under design/baseline-growth.d/. These tests pin
the render's rules — files in name order, records in file
order, a record standing twice standing once, one canonical
form — and the check that the committed ledger in this tree is
that render, so a hand-edited ledger fails here as it does at
the pawl. Since #2211 a branch carries growth records only and
leaves the tree's ledger as it stood; since #2935 the record a
branch carries is a claim (no "from"), and the landing
assembly — TheAssembly below — assigns the "from" from the
entry's value in the landing base's baselines.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "baseline_growth", REPO / "tools" / "baseline_growth.py")
bg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bg)


def record(path="tools/x.py", frm=100, to=200, issue="#2179"):
    return {"baseline": "design/file-cap-baseline.json", "path": path,
            "from": frm, "to": to, "reason": "the raise", "issue": issue}


class TheUnion(unittest.TestCase):
    def test_groups_union_in_order(self):
        a, b, c = record("a.py"), record("b.py"), record("c.py")
        self.assertEqual(bg.union_records([[a, b], [c]]), [a, b, c])

    def test_a_record_standing_twice_stands_once(self):
        a, b = record("a.py"), record("b.py")
        self.assertEqual(bg.union_records([[a, b], [a]]), [a, b])

    def test_the_render_is_canonical_and_idempotent(self):
        records = [record("b.py"), record("a.py")]
        text = bg.render_text(records)
        self.assertEqual(json.loads(text), records)
        self.assertEqual(bg.render_text(json.loads(text)), text)
        self.assertTrue(text.endswith("]\n"))


class Collect(unittest.TestCase):
    def test_collect_reads_files_in_name_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record_dir = root / bg.GROWTH_RECORD_DIR
            record_dir.mkdir(parents=True)
            (record_dir / "0002-b.json").write_text(
                json.dumps([record("b.py")]), encoding="utf-8")
            (record_dir / "0001-a.json").write_text(
                json.dumps([record("a.py")]), encoding="utf-8")
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            self.assertEqual([r["path"] for r in records], ["a.py", "b.py"])

    def test_an_unreadable_growth_record_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record_dir = root / bg.GROWTH_RECORD_DIR
            record_dir.mkdir(parents=True)
            (record_dir / "0001-a.json").write_text('{"not": "a list"}',
                                               encoding="utf-8")
            records, problems = bg.collect(root)
            self.assertEqual(records, [])
            self.assertEqual(len(problems), 1)
            self.assertIn("must be a JSON list", problems[0])


class TheCommittedTree(unittest.TestCase):
    def test_no_record_stands_in_the_ledger_that_no_growth_record_carries(self):
        # The ledger is a render of landed growth records: on
        # main, once the carry has run, it is the render of the
        # whole union; on a branch (or on main between a landing
        # and its carry) it is the render of the growth records
        # landed so far. Either way every record in it stands in
        # the computed render of the tree's growth records, in
        # the render's order — a record no growth record carries
        # (the hand-carried shape) fails here, as does a shuffle.
        # Byte-equality with the whole union is the carry's own
        # check on main, not a branch invariant (issue #2211).
        # In the database form (issue #3230) the growth records
        # stand as rows, not files: the tree-side statement is
        # that the ledger stands as a render — its text the
        # canonical render of its own records — and the
        # correspondence to the rows is the weekly act's read.
        ledger = json.loads((REPO / bg.LEDGER).read_text(
            encoding="utf-8-sig"))
        if not (REPO / bg.GROWTH_RECORD_DIR).is_dir():
            text = (REPO / bg.LEDGER).read_text(encoding="utf-8")
            self.assertEqual(text, bg.render_text(ledger))
            return
        records, problems = bg.collect(REPO)
        self.assertEqual(problems, [])
        standing = [bg.render_text([r]) for r in records]
        carried = [bg.render_text([r]) for r in ledger]
        self.assertTrue(all(c in standing for c in carried))
        positions = [standing.index(c) for c in carried]
        self.assertEqual(positions, sorted(positions))

    def test_every_committed_record_is_well_formed(self):
        # The pawl's record grammar, applied to the whole union:
        # the migration carried the ledger's history whole, so
        # every standing record names its baseline, path, move,
        # reason and issue. In the database form (issue #3230)
        # the union stands in the ledger render itself, and
        # the grammar judges its records there.
        import importlib.util as iu
        spec2 = iu.spec_from_file_location(
            "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
        bp = iu.module_from_spec(spec2)
        spec2.loader.exec_module(bp)
        if not (REPO / bg.GROWTH_RECORD_DIR).is_dir():
            records = json.loads((REPO / bg.LEDGER).read_text(
                encoding="utf-8-sig"))
            self.assertTrue(records)
            for rec in records:
                self.assertEqual(bp._record_problem(rec), "", rec)
            return
        records, problems = bg.collect(REPO)
        self.assertEqual(problems, [])
        self.assertTrue(records)
        for rec in records:
            self.assertEqual(bp._record_problem(rec), "", rec)


FC = "design/file-cap-baseline.json"


def growth(path="tools/x.py", frm=200, to=250,
           reason="the wiring this change adds", issue="#2034",
           baseline=FC):
    return {"baseline": baseline, "path": path, "from": frm, "to": to,
            "reason": reason, "issue": issue}


def claim(path="tools/x.py", to=250,
          reason="the wiring this change adds", issue="#2935",
          baseline=FC):
    return {"baseline": baseline, "path": path, "to": to,
            "reason": reason, "issue": issue}


def _git_root(tmp, entries=None):
    """A git root whose committed baselines are the assembly's
    base: the file-cap baseline holding `entries`, an empty
    docs baseline, an empty growth record directory."""
    import subprocess
    root = Path(tmp)
    (root / "design").mkdir(parents=True)
    entries = entries or {"tools/x.py": 100}
    (root / FC).write_text(
        json.dumps([{"path": p, "bytes": b} for p, b in entries.items()]),
        encoding="utf-8")
    (root / "design/docs-baseline.json").write_text("[]", encoding="utf-8")
    (root / bg.GROWTH_RECORD_DIR).mkdir()
    for cmd in (["init", "-q"], ["add", "-A"],
                ["-c", "user.email=t@t", "-c", "user.name=t",
                 "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(root), *cmd], check=True,
                       capture_output=True)
    return root


def _write_claim(root, name, rec):
    (root / bg.GROWTH_RECORD_DIR / name).write_text(
        json.dumps([rec]), encoding="utf-8")


class TheAssembly(unittest.TestCase):
    """Issue #2935: the branch writes the claim; the landing
    assembly assigns its from from the entry's value in the
    base's baselines — the chain as it stands when the record
    lands, not as it stood when the branch was written."""

    def test_assemble_assigns_from_from_the_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _git_root(tmp)
            _write_claim(root, "2935-move.json", claim())
            assembled = bg.assemble_claims(root, base_ref="HEAD")
            self.assertEqual(len(assembled), 1)
            rec, name = assembled[0]
            self.assertEqual(name, "2935-move.json")
            self.assertEqual(rec, growth(frm=100, to=250, issue="#2935"))
            written = json.loads((root / bg.GROWTH_RECORD_DIR / name)
                                 .read_text(encoding="utf-8"))
            self.assertEqual(written, [rec])
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            self.assertIn(rec, records)

    def test_assemble_stages_claims_on_one_entry_in_ascending_to_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _git_root(tmp)
            _write_claim(root, "2935-b.json", claim(to=250))
            _write_claim(root, "2935-a.json", claim(to=200))
            assembled = bg.assemble_claims(root, base_ref="HEAD")
            self.assertEqual([(r["from"], r["to"]) for r, _ in assembled],
                             [(100, 200), (200, 250)])

    def test_assemble_a_new_entry_chains_from_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _git_root(tmp)
            _write_claim(root, "2935-new.json",
                         claim(path="tools/y.py", to=80))
            assembled = bg.assemble_claims(root, base_ref="HEAD")
            self.assertEqual(assembled[0][0]["from"], None)
            self.assertEqual(assembled[0][0]["to"], 80)

    def test_assemble_refuses_a_claim_naming_no_upward_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _git_root(tmp)
            _write_claim(root, "2935-move.json", claim(to=90))
            with self.assertRaises(bg.Refusal) as caught:
                bg.assemble_claims(root, base_ref="HEAD")
            self.assertIn("no upward move", str(caught.exception))
            written = json.loads(
                (root / bg.GROWTH_RECORD_DIR / "2935-move.json")
                .read_text(encoding="utf-8"))
            self.assertNotIn("from", written[0])

    def test_assemble_with_no_claims_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _git_root(tmp)
            self.assertEqual(bg.assemble_claims(root, base_ref="HEAD"), [])

    def test_the_claim_form_agrees_with_the_pawls(self):
        spec2 = importlib.util.spec_from_file_location(
            "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
        bp = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(bp)
        cases = [claim(), claim(issue="2935"), claim(reason=""),
                 claim(to="250"), claim(baseline="design/other.json"),
                 claim(path=""), dict(claim(), **{"from": 100})]
        for rec in cases:
            self.assertEqual(bg.claim_problem(rec),
                             bp._growth_claim_problem(rec), rec)


class RefusalForm(unittest.TestCase):
    def test_a_malformed_claim_is_refused_with_the_form_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _git_root(tmp)
            _write_claim(root, "2935-move.json", claim(issue="2935"))
            with self.assertRaises(bg.Refusal) as caught:
                bg.assemble_claims(root, base_ref="HEAD")
            message = str(caught.exception)
            self.assertIn("cannot stand", message)
            self.assertIn('"issue": "#<number>"', message)
            written = json.loads(
                (root / bg.GROWTH_RECORD_DIR / "2935-move.json")
                .read_text(encoding="utf-8"))
            self.assertNotIn("from", written[0])

    def test_an_empty_reason_is_refused(self):
        self.assertIn("no reason", bg.record_problem(growth(reason="  ")))

    def test_a_downward_move_is_refused(self):
        self.assertIn("not upward",
                      bg.record_problem(growth(frm=300, to=250)))

    def test_the_form_agrees_with_the_pawls(self):
        spec2 = importlib.util.spec_from_file_location(
            "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
        bp = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(bp)
        cases = [growth(), growth(issue="2034"), growth(reason=""),
                 growth(frm="200"), growth(to=True),
                 growth(baseline="design/other.json"),
                 growth(path=""), growth(frm=None)]
        for rec in cases:
            self.assertEqual(bg.record_problem(rec),
                             bp._record_problem(rec), rec)

    def test_the_render_text_agrees_with_the_pawls(self):
        # The pawl restates the renderer's canonical text to
        # judge the landing render (issue #2256) byte for byte;
        # the two must produce the same bytes for any records.
        spec2 = importlib.util.spec_from_file_location(
            "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
        bp = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(bp)
        cases = [[], [record("a.py")],
                 [record("b.py"), record("a.py", frm=None)]]
        for records in cases:
            self.assertEqual(bp._render_text(records),
                             bg.render_text(records), records)


class TheDatabaseForm(unittest.TestCase):
    """Issue #3230: where the growth record population does
    not stand, the tool's render and assembly name the
    database form and write nothing — the ledger renders
    from baselines_depthdriver, and a claim banks as a row."""

    def test_every_mode_refuses_and_writes_nothing(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "design").mkdir(parents=True)
            ledger = root / bg.LEDGER
            ledger.write_text("[]\n", encoding="utf-8")
            stood = bg.REPO
            bg.REPO = root
            try:
                for argv in ([], ["--write"], ["--assemble"]):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        code = bg.main(argv)
                    self.assertEqual(code, 1, argv)
                    self.assertIn("baselines_depthdriver",
                                  out.getvalue())
            finally:
                bg.REPO = stood
            self.assertEqual(ledger.read_text(encoding="utf-8"),
                             "[]\n")


if __name__ == "__main__":
    unittest.main()
