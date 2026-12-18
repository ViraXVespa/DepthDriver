"""The growth ledger renderer (tools/baseline_growth.py, #2179).

The ledger is derived content: it renders from the per-change
growth records under design/baseline-growth.d/. These tests pin
the render's rules — files in name order, records in file
order, a record standing twice standing once, one canonical
form — and the check that the committed ledger in this tree is
that render, so a hand-edited ledger fails here as it does at
the pawl. Since #2211 the append writes the growth record only
and leaves the tree's ledger as it stood: a branch carries
growth records, and the render the checks judge is computed
from them.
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
        records, problems = bg.collect(REPO)
        self.assertEqual(problems, [])
        ledger = json.loads((REPO / bg.LEDGER).read_text(
            encoding="utf-8-sig"))
        standing = [bg.render_text([r]) for r in records]
        carried = [bg.render_text([r]) for r in ledger]
        self.assertTrue(all(c in standing for c in carried))
        positions = [standing.index(c) for c in carried]
        self.assertEqual(positions, sorted(positions))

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
    record_dir = root / bg.GROWTH_RECORD_DIR
    record_dir.mkdir()
    (record_dir / "0001-first.json").write_text(
        json.dumps([{"baseline": FC, "path": "tools/x.py", "from": 100,
                     "to": 200, "reason": "the first move",
                     "issue": "#1"}]),
        encoding="utf-8")
    records, problems = bg.collect(root)
    assert not problems
    (root / bg.LEDGER).write_text(bg.render_text(records), encoding="utf-8")
    return root


class Append(unittest.TestCase):
    def test_append_writes_the_growth_record_and_leaves_the_ledger(self):
        # Issue #2211: the append writes the growth record only.
        # The tree's ledger stands byte for byte as it stood;
        # the computed render of the tree's growth records — the
        # render the checks judge — gains exactly the record's
        # line.
        with tempfile.TemporaryDirectory() as tmp:
            root = _root(tmp)
            before = (root / bg.LEDGER).read_text(encoding="utf-8")
            rec, name = bg.append_record(
                root, path="tools/x.py", to=250,
                reason="the wiring this change adds", issue="#2034",
                slug="wiring", frm=200)
            self.assertEqual(rec, growth())
            self.assertEqual(name, "2034-wiring.json")
            self.assertEqual((root / bg.LEDGER).read_text(encoding="utf-8"),
                             before)
            written = json.loads((root / bg.GROWTH_RECORD_DIR / name)
                               .read_text(encoding="utf-8"))
            self.assertEqual(written, [rec])
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            rendered = bg.render_text(records)
            line = ledger_line(rendered, rec)
            self.assertEqual(rendered.replace(line + ",\n", "", 1)
                             .replace(",\n" + line, "", 1), before)

    def test_append_against_mains_bytes(self):
        # The standing tree's growth records, copied, with the
        # ledger standing as a landed main's does: the render of
        # the copied growth records, byte for byte. The append
        # leaves that ledger untouched, and the computed render
        # gains exactly the record's line.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "design").mkdir(parents=True)
            import shutil
            shutil.copytree(REPO / bg.GROWTH_RECORD_DIR, root / bg.GROWTH_RECORD_DIR)
            for rel in (FC, "design/docs-baseline.json"):
                shutil.copy(REPO / rel, root / rel)
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            (root / bg.LEDGER).write_text(bg.render_text(records),
                                          encoding="utf-8")
            before = (root / bg.LEDGER).read_text(encoding="utf-8")
            entries = bg.parse_entries((root / FC).read_text(
                encoding="utf-8"), FC)
            path, head = next(iter(entries.items()))
            rec, _ = bg.append_record(
                root, path=path, to=head, reason="the test move",
                issue="#2034", slug="test-move", frm=head - 5)
            self.assertEqual((root / bg.LEDGER).read_text(encoding="utf-8"),
                             before)
            records, problems = bg.collect(root)
            self.assertEqual(problems, [])
            rendered = bg.render_text(records)
            line = ledger_line(rendered, rec)
            self.assertEqual(rendered.replace(line + ",\n", "", 1)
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
            self.assertFalse((root / bg.GROWTH_RECORD_DIR / "2034-wiring.json")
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
            self.assertFalse((root / bg.GROWTH_RECORD_DIR / "2034-wiring.json")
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


if __name__ == "__main__":
    unittest.main()
