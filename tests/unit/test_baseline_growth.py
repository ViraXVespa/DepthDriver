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


FC = "design/file-cap-baseline.json"


def growth(path="tools/x.py", frm=200, to=250,
           reason="the wiring this change adds", issue="#2034",
           baseline=FC):
    return {"baseline": baseline, "path": path, "from": frm, "to": to,
            "reason": reason, "issue": issue}


def ledger_line(ledger_text, rec):
    """The line the record stands on in a rendered ledger."""
    for parsed in json.loads(ledger_text):
        if parsed == rec:
            return bg.render_text([parsed]).splitlines()[1]
    raise AssertionError("the record does not stand in the ledger")


def _root(tmp, head_bytes=250):
    root = Path(tmp)
    (root / "design").mkdir(parents=True)
    (root / FC).write_text(json.dumps([{"path": "tools/x.py",
                                        "bytes": head_bytes}]),
                           encoding="utf-8")
    (root / "design/docs-baseline.json").write_text("[]", encoding="utf-8")
    denom = root / bg.DENOM_DIR
    denom.mkdir()
    (denom / "0001-first.json").write_text(
        json.dumps([{"baseline": FC, "path": "tools/x.py", "from": 100,
                     "to": 200, "reason": "the first move",
                     "issue": "#1"}]),
        encoding="utf-8")
    records, problems = bg.collect(root)
    assert not problems
    (root / bg.LEDGER).write_text(bg.render_text(records), encoding="utf-8")
    return root


class Append(unittest.TestCase):
    def test_append_changes_no_other_byte_of_the_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root(tmp)
            before = (root / bg.LEDGER).read_text(encoding="utf-8")
            rec, name = bg.append_record(
                root, path="tools/x.py", to=250,
                reason="the wiring this change adds", issue="#2034",
                slug="wiring", frm=200)
            self.assertEqual(rec, growth())
            self.assertEqual(name, "2034-wiring.json")
            after = (root / bg.LEDGER).read_text(encoding="utf-8")
            line = ledger_line(after, rec)
            self.assertEqual(after.replace(line + ",\n", "", 1)
                             .replace(",\n" + line, "", 1), before)
            denom = json.loads((root / bg.DENOM_DIR / name)
                               .read_text(encoding="utf-8"))
            self.assertEqual(denom, [rec])

    def test_append_against_mains_bytes(self):
        # The standing tree's denominations and ledger, copied:
        # the render of the copy is main's ledger byte for byte,
        # and the append adds exactly the record's line to it.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "design").mkdir(parents=True)
            import shutil
            shutil.copytree(REPO / bg.DENOM_DIR, root / bg.DENOM_DIR)
            for rel in (FC, "design/docs-baseline.json"):
                shutil.copy(REPO / rel, root / rel)
            before = (REPO / bg.LEDGER).read_text(encoding="utf-8-sig")
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            self.assertEqual(bg.render_text(records), before)
            entries = bg.parse_entries((root / FC).read_text(
                encoding="utf-8"), FC)
            path, head = next(iter(entries.items()))
            rec, _ = bg.append_record(
                root, path=path, to=head, reason="the test move",
                issue="#2034", slug="test-move", frm=head - 5)
            after = (root / bg.LEDGER).read_text(encoding="utf-8")
            line = ledger_line(after, rec)
            self.assertEqual(after.replace(line + ",\n", "", 1)
                             .replace(",\n" + line, "", 1), before)


class ChainCheck(unittest.TestCase):
    def test_the_chain_verifies_byte_exact(self):
        self.assertEqual(bg.chain_problem(growth(), 200, 250), "")

    def test_a_new_entry_chains_from_null(self):
        self.assertEqual(bg.chain_problem(growth(frm=None), None, 250), "")

    def test_from_must_be_where_the_baseline_stood(self):
        found = bg.chain_problem(growth(), 190, 250)
        self.assertIn("from (200)", found)
        self.assertIn("at the base (190)", found)

    def test_append_refuses_a_move_the_baseline_did_not_make(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root(tmp)
            before = (root / bg.LEDGER).read_text(encoding="utf-8")
            with self.assertRaises(bg.Refusal) as caught:
                bg.append_record(root, path="tools/x.py", to=999,
                                 reason="the wiring", issue="#2034",
                                 slug="wiring", frm=200)
            self.assertIn("chain does not verify", str(caught.exception))
            self.assertEqual((root / bg.LEDGER).read_text(encoding="utf-8"),
                             before)
            self.assertFalse((root / bg.DENOM_DIR / "2034-wiring.json")
                             .exists())


class RefusalForm(unittest.TestCase):
    def test_a_malformed_record_is_refused_with_the_form_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root(tmp)
            with self.assertRaises(bg.Refusal) as caught:
                bg.append_record(root, path="tools/x.py", to=250,
                                 reason="the wiring", issue="2034",
                                 slug="wiring", frm=200)
            message = str(caught.exception)
            self.assertIn("expected form", message)
            self.assertIn('"issue": "#<number>"', message)
            self.assertFalse((root / bg.DENOM_DIR / "2034-wiring.json")
                             .exists())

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


if __name__ == "__main__":
    unittest.main()
