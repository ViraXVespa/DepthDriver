"""The fingerprint records' landing machinery (tools/fingerprint_records.py,
issue #2212).

Records are authored in flight unnumbered (next-<slug>.json, seq
null) and the landing assigns the standing number, so these tests
plant the change shapes in those terms: a record added with its
number already assigned is named by the check, a standing record
edited or removed is named, an unnumbered record passes, and the
assignment plan numbers moves in landing order — a move's
companion views sharing its number, distinct moves consecutive.
The numbering itself never appears in a pull request (issue
#2238): the carry workflow runs the assignment on main after the
merge, and verify — the landed read the carry runs before and
after — is planted here too: a chain that folds whole passes, a
record standing in flight form is named on the strict read and
permitted on the in-flight one, a seq that disagrees with its
name is named, a duplicate pin is named, and a record written
against the wrong base is named by the fold.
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


def move(seq, pin, supersedes, values):
    return json.dumps(
        {"seq": seq, "pin": pin, "issues": ["#9001"],
         "note": "a synthetic move for the records tests",
         "supersedes": supersedes, "values": values},
        indent=2, sort_keys=True) + "\n"


def chain():
    """A two-move standing chain that folds whole: the first
    move's superseded values are the baseline population, the
    second move supersedes what the first one's values left."""
    return {
        "001-9001.json": move(
            1, "PRE_9001_ACTION_FINGERPRINTS",
            {"action:tile": "aaaa0000aaaa0000",
             "action:wang": "cccc0000cccc0000"},
            {"action:tile": "bbbb0000bbbb0000",
             "action:wang": "dddd0000dddd0000"}),
        "002-9002.json": move(
            2, "PRE_9002_ACTION_FINGERPRINTS",
            {"action:tile": "bbbb0000bbbb0000"},
            {"action:tile": "eeee0000eeee0000"}),
    }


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

    def test_a_landing_pair_passes(self):
        """The assignment itself: an in-flight record at the base
        whose numbered form stands in the change, identical but
        for the seq the landing wrote, is named on neither side —
        without this the land verb's own commit could never pass
        the check that guards it."""
        problems = fr.check({"next-9001.json": record(None)},
                            {"073-9001.json": record(73)})
        self.assertEqual(problems, [])

    def test_a_landing_pair_whose_record_moved_is_named(self):
        """A numbered form whose record moved beyond the seq is an
        edit wearing a rename's clothes: both sides are named."""
        moved = json.dumps(
            {"seq": 73, "pin": "PRE_9001_ACTION_FINGERPRINTS",
             "issues": ["#9001"], "note": "a different note entirely",
             "supersedes": {"action:tile": "aaaa0000aaaa0000"},
             "values": {"action:tile": "bbbb0000bbbb0000"}},
            indent=2, sort_keys=True) + "\n"
        problems = fr.check({"next-9001.json": record(None)},
                            {"073-9001.json": moved})
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("removed" in p for p in problems))
        self.assertTrue(any("073-9001.json" in p for p in problems))

    def test_an_in_flight_record_removed_without_landing_is_named(self):
        problems = fr.check({"next-9001.json": record(None)}, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("removed", problems[0])

    def test_a_numbered_record_with_no_in_flight_base_is_named(self):
        problems = fr.check({"next-9002.json": record(None)},
                            {"073-9001.json": record(73)})
        self.assertTrue(any("073-9001.json" in p for p in problems))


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

    def test_the_1956_move_takes_076(self):
        """The first proof of the carry route (issue #2238): the
        #1956 records landed in flight form behind a standing
        chain whose highest number is 75, and the assignment the
        carry runs on main gives the move's three files 076."""
        plan = fr.plan_assignments(
            set(range(1, 76)),
            ["next-1956-workflow.json", "next-1956.json",
             "next-1956-territory.json"])
        self.assertEqual(
            plan,
            [("next-1956.json", "076-1956.json", 76),
             ("next-1956-territory.json", "076-1956-territory.json", 76),
             ("next-1956-workflow.json", "076-1956-workflow.json", 76)])


class VerifyTests(unittest.TestCase):
    def test_a_chain_that_folds_whole_passes(self):
        self.assertEqual(fr.verify_records(chain(), False), [])
        self.assertEqual(fr.verify_records(chain(), True), [])

    def test_an_in_flight_record_is_named_on_the_landed_read(self):
        files = chain()
        files["next-9003.json"] = move(
            None, "PRE_9003_ACTION_FINGERPRINTS",
            {"action:tile": "eeee0000eeee0000"},
            {"action:tile": "ffff0000ffff0000"})
        problems = fr.verify_records(files, False)
        self.assertEqual(len(problems), 1)
        self.assertIn("next-9003.json", problems[0])
        self.assertIn("in flight form", problems[0])
        # Permitted on the before-read, where it folds after the
        # standing chain, as the suite's load reads it.
        self.assertEqual(fr.verify_records(files, True), [])

    def test_a_seq_that_disagrees_with_its_name_is_named(self):
        files = chain()
        files["002-9002.json"] = move(
            3, "PRE_9002_ACTION_FINGERPRINTS",
            {"action:tile": "bbbb0000bbbb0000"},
            {"action:tile": "eeee0000eeee0000"})
        problems = fr.verify_records(files, True)
        self.assertEqual(len(problems), 1)
        self.assertIn("002-9002.json", problems[0])
        self.assertIn("the standing number its name carries", problems[0])

    def test_a_duplicate_pin_is_named(self):
        files = chain()
        files["002-9002.json"] = move(
            2, "PRE_9001_ACTION_FINGERPRINTS",
            {"action:tile": "bbbb0000bbbb0000"},
            {"action:tile": "eeee0000eeee0000"})
        problems = fr.verify_records(files, True)
        self.assertEqual(len(problems), 1)
        self.assertIn("already fed by 001-9001.json", problems[0])

    def test_a_record_against_the_wrong_base_is_named(self):
        files = chain()
        files["002-9002.json"] = move(
            2, "PRE_9002_ACTION_FINGERPRINTS",
            {"action:tile": "aaaa0000aaaa0000"},
            {"action:tile": "eeee0000eeee0000"})
        problems = fr.verify_records(files, True)
        self.assertEqual(len(problems), 1)
        self.assertIn("002-9002.json", problems[0])
        self.assertIn("written against the wrong base", problems[0])

    def test_a_move_that_changes_nothing_is_named(self):
        files = chain()
        files["002-9002.json"] = move(
            2, "PRE_9002_ACTION_FINGERPRINTS",
            {"action:tile": "bbbb0000bbbb0000"},
            {"action:tile": "bbbb0000bbbb0000"})
        problems = fr.verify_records(files, True)
        self.assertEqual(len(problems), 1)
        self.assertIn("a move that changes nothing is not a move",
                      problems[0])

    def test_the_repos_own_records_verify_as_they_stand(self):
        """The standing set, whatever stands in it: the before-read
        passes whole, and the strict read names exactly the
        records still in flight — the set the carry exists to
        number. This holds before the first carry (the #1956
        records) and after every later one (none standing)."""
        records_dir = REPO / fr.RECORDS_DIR
        files = {p.name: p.read_text(encoding="utf-8-sig")
                 for p in sorted(records_dir.glob("*.json"))}
        self.assertEqual(fr.verify_records(files, True), [])
        in_flight = {n for n in files if fr.IN_FLIGHT.match(n)}
        named = {p.split(":", 1)[0]
                 for p in fr.verify_records(files, False)}
        self.assertEqual(named, in_flight)


if __name__ == "__main__":
    unittest.main()
