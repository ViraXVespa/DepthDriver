"""The baseline pawl (tools/baseline_pawl.py, issue #1730).

The file-cap and docs-size proves judge a tree against the
baseline committed in the same change, so an upward re-save in
the change that grew the file passed every gate — the ratchet
had no pawl. These tests plant the PR shapes the guard exists
to judge: an upward re-save inside a growing change fails
without its record in the growth ledger and passes with it; a
downward re-save passes bare; an orphan record, and a record
that stood at the base edited or removed, fail.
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


def maps(fc_base=None, fc_head=None, docs_base=None, docs_head=None):
    base = {FC: fc_base, DOCS: docs_base}
    head = {FC: fc_head, DOCS: docs_head}
    return base, head


def record(path="tools/x.py", frm=100, to=200, baseline=FC,
           reason="the wiring this change adds", issue="#1730"):
    return {"baseline": baseline, "path": path, "from": frm, "to": to,
            "reason": reason, "issue": issue}


class UpwardMoves(unittest.TestCase):
    def test_upward_resave_without_a_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = bp.check(base, head, [], [])
        self.assertEqual(len(found), 1)
        self.assertIn("tools/x.py rose 100 -> 200", found[0])
        self.assertIn("no record", found[0])

    def test_upward_resave_with_a_matching_record_passes(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        self.assertEqual(bp.check(base, head, [], [record()]), [])

    def test_a_record_for_another_baseline_does_not_cover(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = bp.check(base, head, [], [record(baseline=DOCS)])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))

    def test_a_record_with_the_wrong_to_does_not_cover(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = bp.check(base, head, [], [record(to=250)])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))
        self.assertTrue(any("names no upward move" in p for p in found))

    def test_the_docs_baseline_is_judged_too(self):
        base, head = maps(docs_base={"README.md": 100},
                          docs_head={"README.md": 200})
        found = bp.check(base, head, [], [])
        self.assertEqual(len(found), 1)
        self.assertIn("README.md rose 100 -> 200", found[0])

    def test_new_entry_without_a_record_fails(self):
        base, head = maps(fc_base={}, fc_head={"tools/x.py": 200})
        found = bp.check(base, head, [], [])
        self.assertEqual(len(found), 1)
        self.assertIn("new baseline entry at 200", found[0])

    def test_new_entry_with_a_record_passes(self):
        base, head = maps(fc_base={}, fc_head={"tools/x.py": 200})
        self.assertEqual(bp.check(base, head, [], [record(frm=None)]), [])


class DownwardMoves(unittest.TestCase):
    def test_downward_resave_passes_bare(self):
        base, head = maps(fc_base={"tools/x.py": 200},
                          fc_head={"tools/x.py": 100})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_a_vanished_entry_passes_bare(self):
        base, head = maps(fc_base={"tools/x.py": 200}, fc_head={})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_no_change_passes(self):
        base, head = maps(fc_base={"tools/x.py": 200},
                          fc_head={"tools/x.py": 200})
        self.assertEqual(bp.check(base, head, [], []), [])

    def test_a_deleted_baseline_fails(self):
        base, head = maps(fc_base={"tools/x.py": 200}, fc_head=None)
        found = bp.check(base, head, [], [])
        self.assertEqual(len(found), 1)
        self.assertIn("gone in this change", found[0])


class TheLedger(unittest.TestCase):
    def test_an_orphan_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = bp.check(base, head, [], [record()])
        self.assertEqual(len(found), 1)
        self.assertIn("names no upward move", found[0])

    def test_an_edited_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        stood = record()
        edited = record(reason="a quieter story")
        found = bp.check(base, head, [stood], [edited])
        self.assertTrue(any("edited or removed" in p for p in found))

    def test_a_removed_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = bp.check(base, head, [record()], [])
        self.assertEqual(len(found), 1)
        self.assertIn("edited or removed", found[0])

    def test_a_record_without_a_reason_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = bp.check(base, head, [], [record(reason="  ")])
        self.assertTrue(any("states no reason" in p for p in found))

    def test_a_record_without_an_issue_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = bp.check(base, head, [], [record(issue="the audit")])
        self.assertTrue(any("names no authorising issue" in p for p in found))


class TheParsers(unittest.TestCase):
    def test_a_dupe_record_is_skipped_not_judged(self):
        text = ('[{"path": "a.py", "bytes": 10},'
                ' {"dupe": "x.py", "paths": ["a/x.py", "b/x.py"]}]')
        entries, problem = bp.parse_baseline(text, FC)
        self.assertEqual(problem, "")
        self.assertEqual(entries, {"a.py": 10})

    def test_a_malformed_entry_is_named(self):
        entries, problem = bp.parse_baseline('[{"path": "a.py"}]', FC)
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
