"""The fingerprint records' landing machinery (tools/fingerprint_records.py,
issue #2212).

Records are authored in flight unnumbered (next-<slug>.json, seq
null) and the landing assigns the standing number, so these tests
plant the change shapes in those terms: a record added with its
number already assigned is named by the check, a standing record
edited or removed is named, an unnumbered record passes, and the
assignment plan numbers moves in landing order — a move's
companion views sharing its number, distinct moves consecutive.
"""
import importlib.util
import json
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "fingerprint_records", REPO / "tools" / "fingerprint_records.py")
fr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fr)


def record(seq, pin="PRE_9001_ACTION_FINGERPRINTS"):
    return json.dumps(
        {"seq": seq, "pin": pin, "issues": ["#9001"],
         "note": "a synthetic move for the records tests",
         "supersedes": {"action:tile": "aaaa0000aaaa0000"},
         "values": {"action:tile": "bbbb0000bbbb0000"}},
        indent=2, sort_keys=True) + "\n"


class CheckTests(unittest.TestCase):
    def test_a_record_added_with_its_number_assigned_is_named(self):
        problems = fr.check({}, {"073-9001.json": record(73)})
        self.assertEqual(len(problems), 1)
        self.assertIn("073-9001.json", problems[0])
        self.assertIn("next-9001.json", problems[0])

    def test_an_in_flight_record_carrying_a_seq_is_named(self):
        problems = fr.check({}, {"next-9001.json": record(73)})
        self.assertEqual(len(problems), 1)
        self.assertIn("next-9001.json", problems[0])
        self.assertIn("seq 73", problems[0])

    def test_an_unnumbered_record_passes(self):
        self.assertEqual(fr.check({}, {"next-9001.json": record(None)}), [])

    def test_a_record_under_no_known_name_is_named(self):
        problems = fr.check({}, {"9001.json": record(None)})
        self.assertEqual(len(problems), 1)
        self.assertIn("next-<slug>.json", problems[0])

    def test_a_standing_record_edited_is_named(self):
        problems = fr.check({"072-1933.json": record(72)},
                            {"072-1933.json": record(72) + " "})
        self.assertEqual(len(problems), 1)
        self.assertIn("append-only", problems[0])

    def test_a_standing_record_removed_is_named(self):
        problems = fr.check({"072-1933.json": record(72)}, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("removed", problems[0])

    def test_the_standing_chain_untouched_passes(self):
        files = {"071-1963.json": record(71), "072-1933.json": record(72)}
        self.assertEqual(fr.check(files, dict(files)), [])


class PlanTests(unittest.TestCase):
    def test_one_move_takes_the_standing_chains_next_number(self):
        plan = fr.plan_assignments({71, 72}, ["next-9001.json"])
        self.assertEqual(plan, [("next-9001.json", "073-9001.json", 73)])

    def test_a_moves_companions_share_its_number(self):
        plan = fr.plan_assignments(
            {72}, ["next-9001-workflow.json", "next-9001.json",
                   "next-9001-territory.json"])
        self.assertEqual(
            plan,
            [("next-9001.json", "073-9001.json", 73),
             ("next-9001-territory.json", "073-9001-territory.json", 73),
             ("next-9001-workflow.json", "073-9001-workflow.json", 73)])

    def test_two_moves_take_consecutive_numbers_in_stem_order(self):
        plan = fr.plan_assignments({72}, ["next-9002.json", "next-9001.json"])
        self.assertEqual(
            plan,
            [("next-9001.json", "073-9001.json", 73),
             ("next-9002.json", "074-9002.json", 74)])

    def test_a_companion_without_its_move_is_its_own_move(self):
        """The standing chain's 064 shape: one move's territory view
        and another's workflow view under one number, their stems
        naming different issues — neither stem stands in the set,
        so each is its own move and takes its own number; the fold
        orders them by pin either way, and their case sets are
        disjoint populations."""
        plan = fr.plan_assignments(
            {63}, ["next-2054-workflow.json", "next-2053-territory.json"])
        self.assertEqual(
            plan,
            [("next-2053-territory.json", "064-2053-territory.json", 64),
             ("next-2054-workflow.json", "065-2054-workflow.json", 65)])

    def test_an_empty_chain_starts_at_one(self):
        plan = fr.plan_assignments(set(), ["next-currency.json"])
        self.assertEqual(plan, [("next-currency.json", "001-currency.json", 1)])

    def test_no_in_flight_records_plans_nothing(self):
        self.assertEqual(fr.plan_assignments({72}, []), [])
        self.assertEqual(fr.plan_assignments({72}, ["072-1933.json"]), [])


if __name__ == "__main__":
    unittest.main()
