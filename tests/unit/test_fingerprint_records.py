"""The fingerprint records' landing machinery (tools/fingerprint_records.py,
issue #2212).

Records are authored in flight unnumbered (next-<slug>.json, seq
null) and the landing assigns the standing number inside its own
change, so these tests plant the change shapes in those terms: a
record added with a number the landing does not assign is named
by the check, a standing record edited or removed is named, an
unnumbered record passes, and the assignment plan numbers moves
in landing order — a move's companion views sharing its number,
distinct moves consecutive. The numbering rides the landing act
(issue #2470, generalizing the pure numbering of issue #2238),
and the check's read of it is planted here too: a pure numbering
— the assignment the plan computes over the base's chain,
contents identical apart from seq — passes; a change numbering
its own authored record in the same act passes; a numbering of a
record standing at the base whose mechanical half stands
re-recorded passes, while one whose authored half moved is
named; a number the plan does not assign over the base, or an
in-flight record riding alongside a numbering, is named per
file. And verify, the
landed read, is planted here: a chain that folds whole passes, a
record standing in flight form is named on the strict read and
permitted on the in-flight one, a seq that disagrees with its
name is named, a duplicate pin is named, and a record written
against the wrong base is named by the fold. Draft, the PR-time
derivation aid (issue #2100), is planted here too: the tracked
view filled from the fold and the live derivation, the unrecorded
companions from the base derivation, a drafted set folding whole
and meeting the derivation, and the cases a draft may not record
— a case the change declares, a case that no longer derives, a
pin another record already feeds — named instead of drafted.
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

    def test_a_pure_numbering_passes(self):
        """The numbering's own pull request (issue #2238): the
        in-flight record standing at the base is removed, and the
        same record stands added under the number the assignment
        computes over the base's chain, its contents identical
        apart from seq."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        head = {"071-1963.json": record(71), "072-9001.json": record(72)}
        self.assertEqual(fr.check(base, head), [])

    def test_a_numbering_with_an_altered_authored_half_is_named(self):
        """The re-record vehicle (issue #2470) carries the
        mechanical half only: a numbering whose added record
        rewrites the standing record's note — an authored field —
        is not the record's numbering, and is named."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        altered = record(72).replace("a synthetic move",
                                     "a rewritten move")
        head = {"071-1963.json": record(71), "072-9001.json": altered}
        problems = fr.check(base, head)
        self.assertTrue(any("072-9001.json" in p for p in problems))

    def test_a_numbering_with_a_rerecorded_mechanical_half_passes(self):
        """The cure's own shape (issue #2470): the record standing
        in flight at the base was written against a moved base, so
        its supersedes and values stand re-derived on the merged
        tree in the same act as its numbering — authored half
        identical, seq the plan's — and the change passes."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        rerecorded = record(72).replace("aaaa0000aaaa0000",
                                        "ffff0000ffff0000").replace(
                                            "bbbb0000bbbb0000",
                                            "9999000099990000")
        head = {"071-1963.json": record(71), "072-9001.json": rerecorded}
        self.assertEqual(fr.check(base, head), [])

    def test_a_rerecord_without_its_numbering_is_named(self):
        """An in-place edit of a record standing in flight at the
        base — the re-record attempted without the numbering act
        that carries it — is named as any standing edit."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        edited = record(None).replace("bbbb0000bbbb0000",
                                      "cccc0000cccc0000")
        head = {"071-1963.json": record(71), "next-9001.json": edited}
        problems = fr.check(base, head)
        self.assertTrue(any("next-9001.json" in p for p in problems))

    def test_a_change_numbering_its_own_record_in_act_passes(self):
        """The landing act itself (issue #2470): the change
        authors the move and numbers its record in the same diff —
        no in-flight record stands at the base for it, the number
        is the plan's over the base's chain, and the change
        passes."""
        base = {"071-1963.json": record(71)}
        head = {"071-1963.json": record(71), "072-9001.json": record(72)}
        self.assertEqual(fr.check(base, head), [])

    def test_a_change_numbering_its_own_record_off_plan_is_named(self):
        base = {"071-1963.json": record(71)}
        head = {"071-1963.json": record(71), "073-9001.json": record(73)}
        problems = fr.check(base, head)
        self.assertTrue(any("073-9001.json" in p for p in problems))

    def test_a_numbering_and_a_base_record_numbered_together_pass(self):
        """One landing act numbering two moves: the record
        standing in flight at the base and the change's own, in
        plan order over the base's chain."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        own = move(73, "PRE_9002_ACTION_FINGERPRINTS",
                   {"action:tile": "bbbb0000bbbb0000"},
                   {"action:tile": "eeee0000eeee0000"})
        head = {"071-1963.json": record(71), "072-9001.json": record(72),
                "073-9002.json": own}
        self.assertEqual(fr.check(base, head), [])

    def test_a_numbering_leaving_a_companion_in_flight_is_named(self):
        """A move is numbered whole or not at all: the action view
        numbered while its territory companion stands in flight
        at the head is not the plan's assignment for the move."""
        companion = json.dumps(
            {"seq": None, "pin": "PRE_9001_TERRITORY_ACTION_FINGERPRINTS",
             "issues": ["#9001"], "note": "a synthetic move",
             "supersedes": {"action:tile": "aaaa0000aaaa0000"},
             "values": {}, "values_unrecorded": True},
            indent=2, sort_keys=True) + "\n"
        base = {"071-1963.json": record(71), "next-9001.json": record(None),
                "next-9001-territory.json": companion}
        head = {"071-1963.json": record(71), "072-9001.json": record(72),
                "next-9001-territory.json": companion}
        problems = fr.check(base, head)
        self.assertTrue(any("072-9001.json" in p for p in problems))

    def test_a_numbering_with_a_number_the_plan_does_not_assign_is_named(self):
        """A numbering computed against a stale base: over this
        base the plan assigns 72, so a record standing at 73 is
        not the landing's assignment and is named as any other
        numbered add."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        head = {"071-1963.json": record(71), "073-9001.json": record(73)}
        problems = fr.check(base, head)
        self.assertTrue(any("073-9001.json" in p for p in problems))

    def test_a_numbering_riding_with_another_change_is_named(self):
        """A new in-flight record riding along makes the diff not
        a pure numbering: the numbered add is named, while the new
        record itself is judged as ordinary in-flight authoring."""
        base = {"071-1963.json": record(71), "next-9001.json": record(None)}
        head = {"071-1963.json": record(71), "072-9001.json": record(72),
                "next-9002.json": record(None)}
        problems = fr.check(base, head)
        self.assertTrue(any("072-9001.json" in p for p in problems))
        self.assertFalse(any("next-9002.json" in p for p in problems))

    def test_a_numbering_that_removes_a_standing_record_is_named(self):
        base = {"071-1963.json": record(71),
                "072-1933.json": record(72),
                "next-9001.json": record(None)}
        head = {"071-1963.json": record(71), "073-9001.json": record(73)}
        problems = fr.check(base, head)
        self.assertTrue(any("072-1933.json" in p for p in problems))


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



def draft_live():
    """The change tree's derivation, case id -> (fingerprint,
    kind): one tracked case moved, one untracked action case and
    one workflow case moved against the base, one case of each
    view unmoved, one new untracked case, and an op case standing
    outside the records' surface."""
    return {
        "action:tile": ("ffff0000ffff0000", "action"),
        "action:wang": ("dddd0000dddd0000", "action"),
        "action:mesh": ("1111000011110000", "action"),
        "action:animate": ("2222000022220000", "action"),
        "action:newcase": ("7777000077770000", "action"),
        "workflow:sd3": ("3333000033330000", "workflow"),
        "workflow:sdxl": ("5555000055550000", "workflow"),
        "op:layout": ("6666000066660000", "op"),
    }


def draft_base():
    """The base tree's derivation, case id -> fingerprint: the
    pre-move values of the untracked views, plus one workflow
    case the change removed."""
    return {
        "action:tile": "eeee0000eeee0000",
        "action:wang": "dddd0000dddd0000",
        "action:mesh": "0000111100001111",
        "action:animate": "2222000022220000",
        "workflow:sd3": "4444000044440000",
        "workflow:sdxl": "5555000055550000",
        "workflow:gone": "8888000088880000",
        "op:layout": "6666000066660000",
    }


class DraftTests(unittest.TestCase):
    def test_the_draft_fills_the_tracked_view_from_the_fold_and_the_derivation(self):
        """The tracked record's superseded values are the fold's
        standings (the chain above: tile stands at the second
        move's value), its new values the live derivation, its
        seq null and its pin the move's view — and the unmoved
        tracked case is not in it: a move records the cases it
        moves."""
        drafts, _notes = fr.draft_records(
            "9003", chain(), draft_live(), draft_base())
        rec = drafts["next-9003.json"]
        self.assertEqual(rec["pin"], "PRE_9003_ACTION_FINGERPRINTS")
        self.assertIsNone(rec["seq"])
        self.assertEqual(rec["supersedes"],
                         {"action:tile": "eeee0000eeee0000"})
        self.assertEqual(rec["values"],
                         {"action:tile": "ffff0000ffff0000"})
        self.assertEqual(rec["issues"], [])
        self.assertEqual(rec["note"], "")

    def test_the_draft_writes_the_unrecorded_companions_from_the_base_derivation(self):
        """The territory and workflow companions carry the base
        derivation as their superseded values and no values at
        all, under values_unrecorded — the standing companions'
        form — and only the cases that moved are in them."""
        drafts, _notes = fr.draft_records(
            "9003", chain(), draft_live(), draft_base())
        territory = drafts["next-9003-territory.json"]
        self.assertEqual(territory["pin"],
                         "PRE_9003_TERRITORY_ACTION_FINGERPRINTS")
        self.assertEqual(territory["supersedes"],
                         {"action:mesh": "0000111100001111"})
        self.assertEqual(territory["values"], {})
        self.assertTrue(territory["values_unrecorded"])
        workflow = drafts["next-9003-workflow.json"]
        self.assertEqual(workflow["pin"], "PRE_9003_WORKFLOW_FINGERPRINTS")
        self.assertEqual(workflow["supersedes"],
                         {"workflow:sd3": "4444000044440000"})
        self.assertEqual(workflow["values"], {})
        self.assertTrue(workflow["values_unrecorded"])

    def test_a_drafted_set_folds_whole_and_meets_the_derivation(self):
        """The drafted records, authored (issues and note filled
        as a worker leaves them), join the standing set without a
        problem from the landed read, and the fold they leave
        holds the live derivation for every tracked case — the
        read the suite's pin test makes, so a drafted move is
        the record the pins ask for."""
        drafts, _notes = fr.draft_records(
            "9003", chain(), draft_live(), draft_base())
        files = chain()
        for name, rec in drafts.items():
            rec = dict(rec, issues=["#9003"],
                       note="authored by the worker whose change "
                            "moved the closure")
            files[name] = json.dumps(rec, indent=2, sort_keys=True) + "\n"
        self.assertEqual(fr.verify_records(files, True), [])
        fold = {}
        for rec in fr._parsed_records(files):
            fold.update(rec["values"])
        live = draft_live()
        for case, value in fold.items():
            self.assertEqual(live[case][0], value, case)

    def test_the_draft_names_the_cases_it_cannot_record(self):
        """A case the change declares stood at no base, and a case
        that no longer derives stood at one — neither has a
        superseded value a draft may write, so both are named in
        the notes and absent from the drafts; and an op case,
        outside this surface, is neither drafted nor named."""
        drafts, notes = fr.draft_records(
            "9003", chain(), draft_live(), draft_base())
        named = "\n".join(notes)
        self.assertIn("action:newcase", named)
        self.assertIn("workflow:gone", named)
        self.assertNotIn("op:layout", named)
        for rec in drafts.values():
            self.assertNotIn("action:newcase", rec["supersedes"])
            self.assertNotIn("workflow:gone", rec["supersedes"])
            self.assertNotIn("op:layout", rec["supersedes"])

    def test_a_record_feeding_the_moves_pin_already_standing_drafts_nothing_for_that_view(self):
        """A move whose action pin an in-flight record already
        feeds is that record's to carry: the draft writes nothing
        for the tracked view and names the standing file, while
        the other views draft as usual."""
        files = chain()
        files["next-9003.json"] = move(
            None, "PRE_9003_ACTION_FINGERPRINTS",
            {"action:tile": "eeee0000eeee0000"},
            {"action:tile": "9999000099990000"})
        drafts, notes = fr.draft_records(
            "9003", files, draft_live(), draft_base())
        self.assertNotIn("next-9003.json", drafts)
        self.assertIn("next-9003-territory.json", drafts)
        self.assertTrue(any("next-9003.json" in n for n in notes))

    def test_no_move_drafts_nothing(self):
        """When the derivation agrees with the fold and the base
        in every view, there is no move to record."""
        live = {case: (fp, "workflow" if case.startswith("workflow:")
                       else "action")
                for case, fp in draft_base().items()}
        base = draft_base()
        live["action:tile"] = ("eeee0000eeee0000", "action")
        drafts, _notes = fr.draft_records("9003", chain(), live, base)
        self.assertEqual(drafts, {})


class LandingHeadCheckTests(unittest.TestCase):
    """Issue #3095, slice 1: at a landing head — a head
    containing the base ref's tip — a record still standing
    in flight is refused, naming the assignment the plan
    computes over the base's standing chain. Short of the
    tip the in-flight record keeps its branch form exactly,
    and a lawful numbering at the tip is claimed whole."""

    def test_an_added_record_at_the_tip_is_refused_unnumbered(self):
        base = {"071-1963.json": record(71), "072-1933.json": record(72)}
        head = dict(base, **{"next-9001.json": record(None)})
        problems = fr.check(base, head, landing_head=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("next-9001.json", problems[0])
        self.assertIn("073-9001.json", problems[0])
        self.assertIn("seq 73", problems[0])
        self.assertIn("unnumbered at the tip", problems[0])

    def test_the_same_record_short_of_the_tip_passes(self):
        base = {"071-1963.json": record(71), "072-1933.json": record(72)}
        head = dict(base, **{"next-9001.json": record(None)})
        self.assertEqual(fr.check(base, head), [])

    def test_a_lawful_numbering_at_the_tip_is_claimed_whole(self):
        base = {"071-1963.json": record(71),
                "next-9001.json": record(None)}
        head = {"071-1963.json": record(71),
                "072-9001.json": record(72)}
        self.assertEqual(fr.check(base, head, landing_head=True), [])

    def test_a_standing_record_left_in_flight_by_a_moving_change(self):
        base = {"071-1963.json": record(71),
                "next-9001.json": record(None)}
        head = dict(base, **{
            "next-9002.json": record(None, "PRE_9002_ACTION_FINGERPRINTS")})
        problems = fr.check(base, head, landing_head=True)
        self.assertEqual(len(problems), 2, problems)
        named = " ".join(problems)
        self.assertIn("072-9001.json", named)
        self.assertIn("073-9002.json", named)

    def test_a_standing_record_on_an_untouched_surface_stands_down(self):
        files = {"071-1963.json": record(71),
                 "next-9001.json": record(None)}
        self.assertEqual(
            fr.check(files, dict(files), landing_head=True), [])


if __name__ == "__main__":
    unittest.main()
