"""The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179).

The proves judge a tree against the baseline committed in the
same change, so an upward re-save inside a growing change
failed without its record and passed with it; a downward
re-save passed bare; an orphan record, and a record that stood
at the base edited or removed, failed. Since #2179 the record
is a growth record in design/baseline-growth.d/ — the ledger
renders at landing from the union of growth records — so these
tests plant the PR shapes in those terms: a move covered by a
growth record the change adds, the ledger standing untouched
as it stood at the base, and any change to the ledger — a
hand-carried record or the branch's own render — refused
(issue #2211). The one ledger a pull request may carry is
the landing render itself (issue #2256): judged on the
ledger texts, byte for byte — TheRender below.

Since #2187 the pawl also reads a tree as it stands, no base
(the landed read): the ledger against the render of its own
growth records, whole, a hand-carried record named with the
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


def verdict(base, head, base_groups=(), head_groups=None, ledger=None,
            base_ledger=None):
    """bp.check over growth record groups; by default the head
    growth records are the base's plus nothing, the base ledger
    is the render of the base growth records, and the head ledger
    stands as that same render (not yet re-rendered)."""
    base_groups = [list(g) for g in base_groups]
    head_groups = ([list(g) for g in head_groups] if head_groups is not None
                   else [list(g) for g in base_groups])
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

    def test_upward_resave_with_a_matching_growth_record_passes(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        self.assertEqual(verdict(base, head, head_groups=[[record()]]), [])

    def test_a_record_for_another_baseline_does_not_cover(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_groups=[[record(baseline=DOCS)]])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))

    def test_a_record_with_the_wrong_to_does_not_cover(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_groups=[[record(to=250)]])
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
            verdict(base, head, head_groups=[[record(frm=None)]]), [])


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


class TheGrowthRecords(unittest.TestCase):
    def test_an_orphan_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = verdict(base, head, head_groups=[[record()]])
        self.assertEqual(len(found), 1)
        self.assertIn("names no upward move", found[0])

    def test_an_edited_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        stood = record()
        edited = record(reason="a quieter story")
        found = verdict(base, head, base_groups=[[stood]],
                        head_groups=[[edited]])
        self.assertTrue(any("edited or removed" in p for p in found))

    def test_a_removed_historical_record_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        found = verdict(base, head, base_groups=[[record()]],
                        head_groups=[[]], ledger=[])
        self.assertTrue(any("edited or removed" in p for p in found))

    def test_a_record_without_a_reason_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_groups=[[record(reason="  ")]])
        self.assertTrue(any("states no reason" in p for p in found))

    def test_a_record_without_an_issue_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_groups=[[record(issue="the audit")]])
        self.assertTrue(any("names no authorising issue" in p for p in found))


class TheLedger(unittest.TestCase):
    def test_a_hand_carried_ledger_record_fails(self):
        # The pre-#2179 shape: the record appended to the ledger
        # itself, no growth record. The move is uncovered and the
        # ledger differs from the base's — two failures.
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, ledger=[record()])
        self.assertTrue(any("rose 100 -> 200" in p for p in found))
        self.assertTrue(any("differs from the ledger at the base"
                            in p for p in found))

    def test_a_branch_rendered_ledger_fails(self):
        # The #2179–#2211 shape, retired: the branch re-rendered
        # the ledger over its own growth records. The render is a
        # true render and the move is covered — and the change
        # still fails, because a branch does not carry the
        # ledger at all (issue #2211).
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200})
        found = verdict(base, head, head_groups=[[record()]],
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
        found = verdict(base, head, base_groups=[],
                        base_ledger=[record()], ledger=[])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])


class TheRender(unittest.TestCase):
    """The landing render (issue #2256): with the ledger texts
    read, a change whose baselines and growth records stand as
    they stood at the base and whose ledger is the byte-exact
    render of the base's growth records passes — the one ledger
    a pull request may carry. Every deviation falls back to a
    refusal."""

    def judge(self, *, base_groups=(), head_groups=None, base_ledger,
              ledger, base_text, head_text, moved=False):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 200 if moved else 100})
        head_groups = ([list(g) for g in head_groups]
                       if head_groups is not None
                       else [list(g) for g in base_groups])
        return bp.check(base, head, [list(g) for g in base_groups],
                        head_groups, base_ledger, ledger,
                        base_ledger_text=base_text,
                        head_ledger_text=head_text)

    def test_the_exact_render_passes(self):
        # The backlog's shape: the base ledger stands behind its
        # growth records (the records landed; the render did
        # not), and the change carries the render, nothing else
        # in the surface.
        stood = record()
        self.assertEqual(self.judge(
            base_groups=[[stood]], base_ledger=[], ledger=[stood],
            base_text=bp._render_text([]),
            head_text=bp._render_text([stood])), [])

    def test_a_hand_altered_byte_refuses(self):
        # One byte differs from the render — a space the JSON
        # reads straight past, so the records agree and only
        # the bytes convict it.
        stood = record()
        extra = record(path="tools/y.py", frm=10, to=90)
        exact = bp._render_text([stood, extra])
        altered = exact.replace(",\n", ",\n ", 1)
        self.assertNotEqual(altered, exact)
        found = self.judge(
            base_groups=[[stood, extra]], base_ledger=[],
            ledger=[stood, extra], base_text=bp._render_text([]),
            head_text=altered)
        self.assertEqual(len(found), 1)
        self.assertIn("not the exact render", found[0])

    def test_a_render_bundled_with_a_baseline_move_refuses(self):
        # The render plus another move in the pawl's surface: a
        # baseline re-save, recorded, in the same change.
        # The ledger carried is a true render — of the head's
        # growth records — and the change still refuses: an
        # ordinary change does not carry the ledger (#2211).
        old = record(path="tools/z.py", frm=5, to=9)
        found = self.judge(
            base_groups=[[old]], head_groups=[[old, record()]],
            base_ledger=[old], ledger=[old, record()], moved=True,
            base_text=bp._render_text([old]),
            head_text=bp._render_text([old, record()]))
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])
        self.assertIn("does not carry the ledger", found[0])

    def test_a_branch_render_over_its_own_growth_records_refuses(self):
        # The #2211 shape with the texts read: the change adds
        # the growth record for its move and renders over its
        # own growth records. The render is exact over the
        # head's set — and refuses, because the render a pull
        # request may carry is the base's.
        found = self.judge(
            base_groups=[], head_groups=[[record()]], base_ledger=[],
            ledger=[record()], moved=True,
            base_text=bp._render_text([]),
            head_text=bp._render_text([record()]))
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])

    def test_a_render_from_stale_growth_records_refuses(self):
        # The ledger was rendered from growth records that are
        # not the base's — a superset, as when the renderer's
        # tree stood on a moved main the change is not judged
        # against. The surface stands still and the bytes are a
        # true render of the wrong set.
        stood = record()
        extra = record(path="tools/y.py", frm=10, to=90)
        found = self.judge(
            base_groups=[[stood]], base_ledger=[stood],
            ledger=[stood, extra],
            base_text=bp._render_text([stood]),
            head_text=bp._render_text([stood, extra]))
        self.assertEqual(len(found), 1)
        self.assertIn("not the exact render", found[0])

    def test_a_render_over_a_hand_carried_base_refuses_and_names_it(self):
        # The base ledger carries a record no growth record
        # carries (#2187's shape). The render of the base's
        # growth records would drop it silently; the pawl
        # refuses with the record named instead.
        stood = record()
        stray = record(path="tools/y.py", frm=10, to=90)
        found = self.judge(
            base_groups=[[stood]], base_ledger=[stood, stray],
            ledger=[stood],
            base_text=bp._render_text([stood, stray]),
            head_text=bp._render_text([stood]))
        self.assertTrue(any("at the base:" in p
                            and "tools/y.py 10 -> 90" in p
                            and "hand-carried" in p for p in found),
                        found)

    def test_a_ledger_standing_as_at_the_base_passes_with_texts_read(self):
        stood = record()
        self.assertEqual(self.judge(
            base_groups=[[stood]], base_ledger=[stood], ledger=[stood],
            base_text=bp._render_text([stood]),
            head_text=bp._render_text([stood])), [])


class TheMigration(unittest.TestCase):
    def test_history_carried_into_growth_records_needs_no_move(self):
        # The #2179 migration's shape: the base has a ledger and
        # no growth records; the change carries the ledger's
        # records into a growth record file, verbatim, and the
        # ledger stands untouched, exactly as at the base.
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        stood = record()
        self.assertEqual(
            verdict(base, head, base_groups=[], head_groups=[[stood]],
                    base_ledger=[stood], ledger=[stood]), [])

    def test_a_carried_record_invented_beyond_the_ledger_fails(self):
        base, head = maps(fc_base={"tools/x.py": 100},
                          fc_head={"tools/x.py": 100})
        stood = record()
        invented = record(path="tools/y.py", frm=1, to=2)
        found = verdict(base, head, base_groups=[],
                        head_groups=[[stood, invented]],
                        base_ledger=[stood], ledger=[stood])
        self.assertTrue(any("names no upward move" in p for p in found))


class TheLandedRead(unittest.TestCase):
    """bp.check_landed: the tree as it stands, no base."""

    def test_a_recorded_ledger_passes_whole(self):
        stood = record()
        self.assertEqual(bp.check_landed([[stood]], [stood]), [])

    def test_a_hand_carried_record_is_caught_and_named(self):
        stood = record()
        stray = record(path="tools/y.py", frm=10, to=90)
        found = bp.check_landed([[stood]], [stood, stray])
        self.assertEqual(len(found), 1)
        self.assertIn("tools/y.py 10 -> 90", found[0])
        self.assertIn("no growth record carrying it", found[0])
        self.assertIn("hand-carried", found[0])

    def test_the_2187_stray_is_caught_and_named(self):
        # The record that stood unnamed until #2184's gate: for
        # depthdriver/brand.py, to 29938, no from field, carried
        # in no growth record — and malformed besides.
        stray = {"to": 29938, "path": "depthdriver/brand.py",
                 "baseline": FC}
        found = bp.check_landed([[]], [stray])
        self.assertEqual(len(found), 1)
        self.assertIn("depthdriver/brand.py None -> 29938", found[0])
        self.assertIn("no growth record carrying it", found[0])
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
        self.assertIn("no growth record carrying it", found[0])


class TheLandedReadOnTheStandingTree(unittest.TestCase):
    """The standing tree itself, read whole: the migration's
    records (design/baseline-growth.d/0000-ledger.json) and
    every landed growth record stand in the committed ledger,
    and the ledger is their render — the state the landed
    read must pass, or it would fail every landing. A branch
    carrying growth records not yet landed (issue #2211) is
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
        groups, problems = bp._head_groups()
        self.assertEqual(problems, [])
        ledger = self._ledger()
        self.assertEqual(
            bp.check_landed(groups, ledger, allow_unrendered=True), [])
        for problem in bp.check_landed(groups, ledger):
            self.assertIn("but not in the ledger", problem)

    def test_the_migrations_records_stand_in_the_ledger(self):
        migration, problem = bp.parse_records(
            (REPO / bp.GROWTH_RECORD_DIR / "0000-ledger.json").read_text(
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
