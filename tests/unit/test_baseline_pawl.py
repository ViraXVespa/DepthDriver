"""The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179).

The proves judge a tree against the baseline committed in the
same change, so an upward re-save inside a growing change
failed without its record and passed with it; a downward
re-save passed bare; an orphan record, and a record that stood
at the base edited or removed, failed. Since #2179 the record
is a denomination in design/baseline-growth.d/ — the ledger
renders at landing from the union of denominations — so these
tests plant the PR shapes in those terms: a move covered by a
denomination the change adds, the ledger standing untouched
as it stood at the base, and any change to the ledger — a
hand-carried record or the branch's own render — refused
(issue #2211).

Since #2187 the pawl also reads a tree as it stands, no base
(the landed read): the ledger against the render of its own
denominations, whole, a hand-carried record named with the
record identified — the read the landing carry runs on a push
to main, so a hand-carry is named at its own landing.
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


def verdict(base, head, base_denoms=(), head_denoms=None, ledger=None,
            base_ledger=None):
    """bp.check over denomination groups; by default the head
    denominations are the base's plus nothing, the base ledger
    is the render of the base denominations, and the head ledger
    stands as that same render (not yet re-rendered)."""
    base_groups = [list(g) for g in base_denoms]
    head_groups = ([list(g) for g in head_denoms] if head_denoms is not None
                   else [list(g) for g in base_denoms])
    if base_ledger is None:
        base_ledger = bp._union(base_groups)
    if ledger is None:
        ledger = list(base_ledger)
    return bp.check(base, head, base_groups, head_groups,
                    base_ledger, ledger)


class UpwardMoves(unittest.TestCase):
    def test_upward_resave_without_a_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head)
        self.assertEqual(len(found), 1)
        self.assertIn("tools/x.py rose 100 -> 200", found[0])
        self.assertIn("baseline-growth.d", found[0])

    def test_upward_resave_with_a_matching_denomination_passes(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        self.assertEqual(verdict(base, head, head_denoms=[[record()]]), [])

    def test_a_record_for_another_baseline_does_not_cover(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_denoms=[[record(baseline=DOCS)]])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))

    def test_a_record_with_the_wrong_to_does_not_cover(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_denoms=[[record(to=250)]])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))
        self.assertTrue(any("names no upward move" in p for p in found))

    def test_the_docs_baseline_is_judged_too(self):
        base, head = maps(docs_base={"README.md": 100},
                          docs_head={"README.md": 200})
        found = verdict(base, head)
        self.assertEqual(len(found), 1)
        self.assertIn("README.md rose 100 -> 200", found[0])

    def test_new_entry_without_a_record_fails(self):
        base, head = maps(fc_base={}, fc_head={"tools/x.py": 200})
        found = verdict(base, head)
        self.assertEqual(len(found), 1)
        self.assertIn("new baseline entry at 200", found[0])

    def test_new_entry_with_a_record_passes(self):
        base, head = maps(fc_base={}, fc_head={"tools/x.py": 200})
        self.assertEqual(
            verdict(base, head, head_denoms=[[record(frm=None)]]), [])


class DownwardMoves(unittest.TestCase):
    def test_downward_resave_passes_bare(self):
        base, head = maps(fc_base={"tools/x.py": 200},
                          fc_head={"tools/x.py": 100})
        self.assertEqual(verdict(base, head), [])

    def test_a_vanished_entry_passes_bare(self):
        base, head = maps(fc_base={"tools/x.py": 200}, fc_head={})
        self.assertEqual(verdict(base, head), [])

    def test_no_change_passes(self):
        base, head = maps(fc_base={"tools/x.py": 200},
                          fc_head={"tools/x.py": 200})
        self.assertEqual(verdict(base, head), [])

    def test_a_deleted_baseline_fails(self):
        base, head = maps(fc_base={"tools/x.py": 200}, fc_head=None)
        found = verdict(base, head)
        self.assertEqual(len(found), 1)
        self.assertIn("gone in this change", found[0])


class TheDenominations(unittest.TestCase):
    def test_an_orphan_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = verdict(base, head, head_denoms=[[record()]])
        self.assertEqual(len(found), 1)
        self.assertIn("names no upward move", found[0])

    def test_an_edited_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        stood = record()
        edited = record(reason="a quieter story")
        found = verdict(base, head, base_denoms=[[stood]],
                        head_denoms=[[edited]])
        self.assertTrue(any("edited or removed" in p for p in found))

    def test_a_removed_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = verdict(base, head, base_denoms=[[record()]],
                        head_denoms=[[]], ledger=[])
        self.assertTrue(any("edited or removed" in p for p in found))

    def test_a_record_without_a_reason_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_denoms=[[record(reason="  ")]])
        self.assertTrue(any("states no reason" in p for p in found))

    def test_a_record_without_an_issue_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_denoms=[[record(issue="the audit")]])
        self.assertTrue(any("names no authorising issue" in p for p in found))


class TheLedger(unittest.TestCase):
    def test_a_hand_carried_ledger_record_fails(self):
        # The pre-#2179 shape: the record appended to the ledger
        # itself, no denomination. The move is uncovered and the
        # ledger differs from the base's — two failures.
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, ledger=[record()])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))
        self.assertTrue(any("differs from the ledger at the base"
                            in p for p in found))

    def test_a_branch_rendered_ledger_fails(self):
        # The #2179–#2211 shape, retired: the branch re-rendered
        # the ledger over its own denominations. The render is a
        # true render and the move is covered — and the change
        # still fails, because a branch does not carry the
        # ledger at all (issue #2211).
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_denoms=[[record()]],
                        ledger=[record()])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])
        self.assertIn("does not carry the ledger", found[0])

    def test_any_ledger_change_fails_even_a_well_formed_one(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = verdict(base, head, ledger=[record()])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])

    def test_a_deleted_ledger_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = verdict(base, head, base_denoms=[],
                        base_ledger=[record()], ledger=[])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])


class TheMigration(unittest.TestCase):
    def test_history_carried_into_denominations_needs_no_move(self):
        # The #2179 migration's shape: the base has a ledger and
        # no denominations; the change carries the ledger's
        # records into a denomination file, verbatim, and the
        # ledger stands untouched, exactly as at the base.
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        stood = record()
        self.assertEqual(
            verdict(base, head, base_denoms=[], head_denoms=[[stood]],
                    base_ledger=[stood], ledger=[stood]), [])

    def test_a_carried_record_invented_beyond_the_ledger_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        stood = record()
        invented = record(path="tools/y.py", frm=1, to=2)
        found = verdict(base, head, base_denoms=[],
                        head_denoms=[[stood, invented]],
                        base_ledger=[stood], ledger=[stood])
        self.assertTrue(any("names no upward move" in p for p in found))


class TheLandedRead(unittest.TestCase):
    """bp.check_landed: the tree as it stands, no base."""

    def test_a_denominated_ledger_passes_whole(self):
        stood = record()
        self.assertEqual(bp.check_landed([[stood]], [stood]), [])

    def test_a_hand_carried_record_is_caught_and_named(self):
        stood = record()
        stray = record(path="tools/y.py", frm=10, to=90)
        found = bp.check_landed([[stood]], [stood, stray])
        self.assertEqual(len(found), 1)
        self.assertIn("tools/y.py 10 -> 90", found[0])
        self.assertIn("no denomination carrying it", found[0])
        self.assertIn("hand-carried", found[0])

    def test_the_2187_stray_is_caught_and_named(self):
        # The record that stood unnamed until #2184's gate: for
        # depthdriver/brand.py, to 29938, no from field, carried
        # in no denomination — and malformed besides.
        stray = {"to": 29938, "path": "depthdriver/brand.py",
                 "baseline": FC}
        found = bp.check_landed([[]], [stray])
        self.assertEqual(len(found), 1)
        self.assertIn("depthdriver/brand.py None -> 29938", found[0])
        self.assertIn("no denomination carrying it", found[0])
        self.assertIn("cannot stand as a record", found[0])

    def test_a_hand_carried_record_fails_the_pre_carry_read_too(self):
        stood = record()
        stray = record(path="tools/y.py", frm=10, to=90)
        found = bp.check_landed([[stood]], [stood, stray],
                                allow_unrendered=True)
        self.assertEqual(len(found), 1)
        self.assertIn("hand-carried", found[0])

    def test_an_unrendered_record_is_named_whole(self):
        stood = record()
        landed = record(path="tools/y.py", frm=10, to=90)
        found = bp.check_landed([[stood, landed]], [stood])
        self.assertEqual(len(found), 1)
        self.assertIn("tools/y.py 10 -> 90", found[0])
        self.assertIn("but not in the ledger", found[0])

    def test_an_unrendered_record_is_permitted_pre_carry(self):
        stood = record()
        landed = record(path="tools/y.py", frm=10, to=90)
        self.assertEqual(
            bp.check_landed([[stood, landed]], [stood],
                            allow_unrendered=True), [])

    def test_the_render_in_another_order_is_named(self):
        a = record()
        b = record(path="tools/y.py", frm=10, to=90)
        found = bp.check_landed([[a, b]], [b, a])
        self.assertEqual(len(found), 1)
        self.assertIn("order the render does not produce", found[0])

    def test_a_record_standing_twice_in_the_ledger_is_named(self):
        stood = record()
        found = bp.check_landed([[stood]], [stood, stood])
        self.assertEqual(len(found), 1)
        self.assertIn("no denomination carrying it", found[0])


class TheLandedReadOnTheStandingTree(unittest.TestCase):
    """The standing tree itself, read whole: the migration's
    records (design/baseline-growth.d/0000-ledger.json) and
    every landed denomination stand in the committed ledger,
    and the ledger is their render — the state the landed
    read must pass, or it would fail every landing. A branch
    carrying denominations not yet landed (issue #2211) is
    the one permitted difference: its records stand
    unrendered until the carry renders them, so the bare
    read may name only those, and the read with unrendered
    permitted passes whole."""

    def _ledger(self):
        ledger, problem = bp.parse_records(
            (REPO / bp.LEDGER).read_text(encoding="utf-8-sig"), bp.LEDGER)
        self.assertEqual(problem, "")
        return ledger

    def test_the_standing_tree_passes_whole(self):
        groups, problems = bp._head_denoms()
        self.assertEqual(problems, [])
        ledger = self._ledger()
        self.assertEqual(
            bp.check_landed(groups, ledger, allow_unrendered=True), [])
        for problem in bp.check_landed(groups, ledger):
            self.assertIn("but not in the ledger", problem)

    def test_the_migrations_records_stand_in_the_ledger(self):
        migration, problem = bp.parse_records(
            (REPO / bp.DENOM_DIR / "0000-ledger.json").read_text(
                encoding="utf-8-sig"), "0000-ledger.json")
        self.assertEqual(problem, "")
        self.assertTrue(migration)
        ledger_canons = {bp._canon(r) for r in self._ledger()}
        for rec in migration:
            self.assertIn(bp._canon(rec), ledger_canons, rec)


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

    def test_an_unreadable_record_list_is_named(self):
        records, problem = bp.parse_records('{"not": "a list"}', "x.json")
        self.assertIsNone(records)
        self.assertIn("must be a JSON list", problem)

    def test_no_file_is_a_state_not_a_problem(self):
        self.assertEqual(bp.parse_baseline(None, FC), (None, ""))
        self.assertEqual(bp.parse_records(None, "x.json"), (None, ""))


if __name__ == "__main__":
    unittest.main()
