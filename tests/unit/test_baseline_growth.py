"""The growth ledger renderer (tools/baseline_growth.py, #2179).

The ledger is derived content: it renders from the per-change
denominations under design/baseline-growth.d/. These tests pin
the render's rules — files in name order, records in file
order, a record standing twice standing once, one canonical
form — and the check that the committed ledger in this tree is
that render, so a hand-edited ledger fails here as it does at
the pawl.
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
            denom = root / bg.DENOM_DIR
            denom.mkdir(parents=True)
            (denom / "0002-b.json").write_text(
                json.dumps([record("b.py")]), encoding="utf-8")
            (denom / "0001-a.json").write_text(
                json.dumps([record("a.py")]), encoding="utf-8")
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            self.assertEqual([r["path"] for r in records], ["a.py", "b.py"])

    def test_an_unreadable_denomination_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            denom = root / bg.DENOM_DIR
            denom.mkdir(parents=True)
            (denom / "0001-a.json").write_text('{"not": "a list"}',
                                               encoding="utf-8")
            records, problems = bg.collect(root)
            self.assertEqual(records, [])
            self.assertEqual(len(problems), 1)
            self.assertIn("must be a JSON list", problems[0])


class TheCommittedTree(unittest.TestCase):
    def test_the_committed_ledger_is_the_render_of_its_denominations(self):
        records, problems = bg.collect(REPO)
        self.assertEqual(problems, [])
        ledger = (REPO / bg.LEDGER).read_text(encoding="utf-8-sig")
        self.assertEqual(ledger, bg.render_text(records))

    def test_every_committed_record_is_well_formed(self):
        # The pawl's record grammar, applied to the whole union:
        # the migration carried the ledger's history whole, so
        # every standing record names its baseline, path, move,
        # reason and issue.
        import importlib.util as iu
        spec2 = iu.spec_from_file_location(
            "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
        bp = iu.module_from_spec(spec2)
        spec2.loader.exec_module(bp)
        records, problems = bg.collect(REPO)
        self.assertEqual(problems, [])
        self.assertTrue(records)
        for rec in records:
            self.assertEqual(bp._record_problem(rec), "", rec)


if __name__ == "__main__":
    unittest.main()
