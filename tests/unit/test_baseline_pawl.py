"""The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179).

The pawl began as the ratchet's guard against an upward
re-save passing every gate: it demanded the move's record
in the growth ledger in the same change. Issue #2179 moved
the ledger's records to the landing assembly (GameRight
#760), and the pawl's grammar moved with it. These tests
plant the shapes the guard now judges: an upward re-save
carrying only its raise record on the entry passes with no
ledger record in the change (the retired demand); a ledger
record the landing assembly would derive from the entry's
raise passes; a hand-authored record — a second wording of
the move beside the raise's own — fails; an orphan record,
and a record that stood at the base edited or removed,
fail.
"""
import importlib.util
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

FC = "design/file-cap-baseline.json"
DOCS = "design/docs-baseline.json"

REASON = "the wiring this change adds"
ISSUE = "#1730"


def ent(size, raises=()):
    return {"bytes": size, "raises": list(raises)}


def raise_rec(frm=100, to=200, reason=REASON, issue=ISSUE):
    return {"from": frm, "to": to, "reason": reason, "issue": issue}


def record(path="tools/x.py", frm=100, to=200, baseline=FC,
           reason=REASON, issue=ISSUE):
    return {"baseline": baseline, "path": path, "from": frm, "to": to,
            "reason": reason, "issue": issue}


def maps(fc_base=None, fc_head=None, docs_base=None, docs_head=None):
    base = {FC: fc_base, DOCS: docs_base}
    head = {FC: fc_head, DOCS: docs_head}
    return base, head


class TheRetiredDemand(unittest.TestCase):
    """A rose entry no longer owes the change a ledger record:
    the record is assembled at landing from the raise on the
    entry. The raise's own coverage is the proves' base
    check's verdict, not this guard's — both shapes pass
    here, denominated so the retirement is a decision on the
    record, not a hole that opened unnoticed."""

    def test_upward_resave_with_a_raise_and_no_ledger_record_passes(self):
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(200, [raise_rec()])})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_upward_resave_without_a_ledger_record_passes(self):
        base, head = maps(fc_base={"tools/x.py": ent(100)},
                          fc_head={"tools/x.py": ent(200)})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_new_entry_without_a_ledger_record_passes(self):
        base, head = maps(
            fc_base={},
            fc_head={"tools/x.py": ent(200, [raise_rec(frm=None)])})
        self.assertEqual(bp.check(base, head, [], []), [])


class DownwardMoves(unittest.TestCase):
    def test_downward_resave_passes_bare(self):
        base, head = maps(fc_base={"tools/x.py": ent(200)},
                          fc_head={"tools/x.py": ent(100)})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_a_vanished_entry_passes_bare(self):
        base, head = maps(fc_base={"tools/x.py": ent(200)}, fc_head={})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_no_change_passes(self):
        base, head = maps(fc_base={"tools/x.py": ent(200)},
                          fc_head={"tools/x.py": ent(200)})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_a_deleted_baseline_fails(self):
        base, head = maps(fc_base={"tools/x.py": ent(200)}, fc_head=None)
        found = bp.check(base, head, [], [])
        self.assertEqual(len(found), 1)
        self.assertIn("gone in this change", found[0])


class TheLedger(unittest.TestCase):
    def test_the_assembled_record_passes(self):
        # The landing head: the entry carries its raise, and the
        # ledger carries exactly the record the assembly derives
        # from it.
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(200, [raise_rec()])})
        self.assertEqual(bp.check(base, head, [], [record()]), [])

    def test_a_staged_chain_assembles_each_segment(self):
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(300, [raise_rec(100, 200),
                                             raise_rec(200, 300)])})
        found = bp.check(base, head, [],
                         [record(frm=100, to=200),
                          record(frm=200, to=300)])
        self.assertEqual(found, [])

    def test_a_new_entrys_assembled_record_passes(self):
        base, head = maps(
            fc_base={},
            fc_head={"tools/x.py": ent(200, [raise_rec(frm=None)])})
        self.assertEqual(
            bp.check(base, head, [], [record(frm=None)]), [])

    def test_the_docs_baseline_is_judged_too(self):
        base, head = maps(
            docs_base={"README.md": ent(100)},
            docs_head={"README.md": ent(200, [raise_rec()])})
        found = bp.check(base, head, [],
                         [record(path="README.md", baseline=DOCS,
                                  reason="a quieter story")])
        self.assertTrue(any("not the record the landing assembly"
                            in p for p in found))

    def test_a_hand_authored_record_fails(self):
        # The move and its raise stand; the ledger record carries
        # a second wording of the reason beside the raise's own.
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(200, [raise_rec()])})
        found = bp.check(base, head, [],
                         [record(reason="a quieter story")])
        self.assertEqual(len(found), 1)
        self.assertIn("not the record the landing assembly derives",
                      found[0])

    def test_a_record_off_the_chain_fails(self):
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(200, [raise_rec()])})
        found = bp.check(base, head, [], [record(to=250)])
        self.assertEqual(len(found), 1)
        self.assertIn("not the record the landing assembly derives",
                      found[0])

    def test_a_record_without_the_raise_fails(self):
        base, head = maps(fc_base={"tools/x.py": ent(100)},
                          fc_head={"tools/x.py": ent(200)})
        found = bp.check(base, head, [], [record()])
        self.assertEqual(len(found), 1)
        self.assertIn("not the record the landing assembly derives",
                      found[0])

    def test_an_orphan_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": ent(100)},
                          fc_head={"tools/x.py": ent(100)})
        found = bp.check(base, head, [], [record()])
        self.assertEqual(len(found), 1)
        self.assertIn("names no upward move", found[0])

    def test_an_edited_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": ent(100)},
                          fc_head={"tools/x.py": ent(200)})
        stood = record()
        edited = record(reason="a quieter story")
        found = bp.check(base, head, [stood], [edited])
        self.assertTrue(any("edited or removed" in p for p in found))

    def test_a_removed_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": ent(100)},
                          fc_head={"tools/x.py": ent(100)})
        found = bp.check(base, head, [record()], [])
        self.assertEqual(len(found), 1)
        self.assertIn("edited or removed", found[0])

    def test_a_record_without_a_reason_fails(self):
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(200, [raise_rec()])})
        found = bp.check(base, head, [], [record(reason="  ")])
        self.assertTrue(any("states no reason" in p for p in found))

    def test_a_record_without_an_issue_fails(self):
        base, head = maps(
            fc_base={"tools/x.py": ent(100)},
            fc_head={"tools/x.py": ent(200, [raise_rec()])})
        found = bp.check(base, head, [], [record(issue="the audit")])
        self.assertTrue(any("names no authorising issue" in p
                            for p in found))


class TheParsers(unittest.TestCase):
    def test_a_dupe_record_is_skipped_not_judged(self):
        text = ('[{"path": "a.py", "bytes": 10},'
                ' {"dupe": "x.py", "paths": ["a/x.py", "b/x.py"]}]')
        entries, problem = bp.parse_baseline(text, FC)
        self.assertEqual(problem, "")
        self.assertEqual(entries, {"a.py": {"bytes": 10, "raises": []}})

    def test_an_entry_carries_its_raises(self):
        text = ('[{"path": "a.py", "bytes": 10, "raises": '
                '[{"from": null, "to": 10, "reason": "r",'
                ' "issue": "#1"}]}]')
        entries, problem = bp.parse_baseline(text, FC)
        self.assertEqual(problem, "")
        self.assertEqual(entries["a.py"]["raises"],
                         [{"from": None, "to": 10, "reason": "r",
                           "issue": "#1"}])

    def test_a_malformed_entry_is_named(self):
        entries, problem = bp.parse_baseline('[{"path": "a.py"}]', FC)
        self.assertIsNone(entries)
        self.assertIn("entry 1", problem)

    def test_a_malformed_raises_is_named(self):
        text = '[{"path": "a.py", "bytes": 10, "raises": "many"}]'
        entries, problem = bp.parse_baseline(text, FC)
        self.assertIsNone(entries)
        self.assertIn("entry 1", problem)

    def test_an_unreadable_ledger_is_named(self):
        records, problem = bp.parse_ledger('{"not": "a list"}')
        self.assertIsNone(records)
        self.assertIn("must be a JSON list", problem)

    def test_no_file_is_a_state_not_a_problem(self):
        self.assertEqual(bp.parse_baseline(None, FC), (None, ""))
        self.assertEqual(bp.parse_ledger(None), (None, ""))


if __name__ == "__main__":
    unittest.main()
