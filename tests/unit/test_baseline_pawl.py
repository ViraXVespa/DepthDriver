"""The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179/#2935).

The pawl judges the records surface of a change. Since #2935
the banks stand in records form — chained records under
state/baseline-records/<baseline>/, the baseline JSON their
fold materialized — and a change stands in one of two shapes:

- a branch change: the JSONs stand as they stood at the base;
  what the change adds stands as claims — a baseline claim
  (the decision, no "after") and a growth claim (the record,
  no "from") — and records standing at the base are
  append-only;
- a landing change: the act judged whole — every claim at
  the base chained by a record carrying its decision, no
  claim standing at the head, each JSON its fold's exact
  materialized text, and the growth records assembled,
  chaining byte-exact across the act's moves.

The ledger is not hand-carried in either shape (issue
#2211); the one ledger a pull request may carry is the
landing render (issue #2256), judged on the ledger texts,
byte for byte — TheRender below. Since #2187 the pawl also
reads a tree as it stands, no base (the landed read).
"""
import importlib.util
import json
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "baseline_pawl", REPO / "tools" / "baseline_pawl.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

FC = "design/file-cap-baseline.json"
DOCS = "design/docs-baseline.json"


def E(path, b):
    return {"path": path, "bytes": b}


def bank(rel, payload=None, records=None, json_text="auto"):
    files = {name: json.dumps(rec) for name, rec in (records or {}).items()}
    if json_text == "auto":
        json_text = bp.payload_text(payload or [])
    return bp.Bank(rel, files, json_text)


def make_banks(fc=None, docs=None):
    return {FC: bank(FC, **(fc or {})), DOCS: bank(DOCS, **(docs or {}))}


def record(path="tools/x.py", frm=100, to=200, baseline=FC,
           reason="the wiring this change adds", issue="#2935"):
    return {"baseline": baseline, "path": path, "from": frm, "to": to,
            "reason": reason, "issue": issue}


def gclaim(path="tools/x.py", to=200, baseline=FC,
           reason="the wiring this change adds", issue="#2935"):
    return {"baseline": baseline, "path": path, "to": to,
            "reason": reason, "issue": issue}


def claim_rec(path, b, kind="raise", baseline=FC):
    return {"baseline": baseline, "kind": kind, "key": {"path": path},
            "entry": E(path, b)}


def bank_rec(path, b, baseline=FC):
    return {"baseline": baseline, "kind": "bank", "key": {"path": path},
            "entry": E(path, b), "after": []}


def step(frm, to, issue="#3069"):
    return {"from": frm, "to": to, "reason": "a recorded step",
            "issue": issue}


def dentry(path, b, steps):
    """A docs-baseline entry: its bytes and the raises
    steps its landed history carries."""
    return {"path": path, "bytes": b, "raises": steps}


def drec(path, entry, kind="raise"):
    return {"baseline": DOCS, "kind": kind, "key": {"path": path},
            "entry": entry}


def chained(rec, after):
    return dict(rec, after=after)


def verdict(fc_base=None, fc_head=None, docs_base=None, docs_head=None,
            base_groups=(), head_groups=None, ledger=None,
            base_ledger=None, base_text=None, head_text=None,
            tip=False):
    """bp.check over planted banks and growth record groups; by
    default the head growth records are the base's, the base
    ledger is the union of the base growth records, and the
    head ledger stands as that same list (not yet re-rendered)."""
    base_groups = [list(g) for g in base_groups]
    head_groups = ([list(g) for g in head_groups] if head_groups is not None
                   else [list(g) for g in base_groups])
    if base_ledger is None:
        base_ledger = bp._union(base_groups)
    if ledger is None:
        ledger = list(base_ledger)
    return bp.check(make_banks(fc_base, docs_base),
                    make_banks(fc_head, docs_head),
                    base_groups, head_groups, base_ledger, ledger,
                    base_ledger_text=base_text, head_ledger_text=head_text,
                    head_contains_base=tip)


class TheBranchForm(unittest.TestCase):
    def test_an_in_branch_claim_passes(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json": claim_rec("tools/x.py", 200)}},
            head_groups=[[gclaim()]])
        self.assertEqual(found, [])

    def test_a_chained_record_without_the_landing_act_fails(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"bank--a.json": bank_rec("tools/x.py", 200)}},
            head_groups=[[gclaim()]])
        self.assertTrue(any("not the fold of its records" in p
                            for p in found), found)

    def test_a_carried_json_is_refused_when_records_stand(self):
        stood = {"bank--a.json": bank_rec("tools/x.py", 100)}
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)], "records": stood},
            fc_head={"payload": [E("tools/x.py", 200)], "records": stood},
            head_groups=[[record()]])
        self.assertTrue(any("not the fold of its records" in p
                            for p in found), found)

    def test_a_growth_record_carrying_its_from_is_refused_in_a_branch(self):
        same = {"payload": [E("tools/x.py", 100)]}
        found = verdict(fc_base=same, fc_head=same,
                        head_groups=[[record()]])
        self.assertTrue(any("carries its from in a branch change" in p
                            for p in found), found)

    def test_a_growth_claim_without_a_reason_fails(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json": claim_rec("tools/x.py", 200)}},
            head_groups=[[gclaim(reason="  ")]])
        self.assertTrue(any("states no reason" in p for p in found), found)

    def test_a_growth_claim_without_an_issue_fails(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json": claim_rec("tools/x.py", 200)}},
            head_groups=[[gclaim(issue="the audit")]])
        self.assertTrue(any("names no authorising issue" in p
                            for p in found), found)

    def test_a_growth_claim_naming_no_upward_move_fails(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"shrink--a.json":
                                 claim_rec("tools/x.py", 90, kind="shrink")}},
            head_groups=[[gclaim(to=90)]])
        self.assertTrue(any("names no upward move" in p for p in found),
                        found)

    def test_staged_growth_claims_pass(self):
        # A merge-up moved the entry again: the branch stages
        # a second claim over the first, and the pair rises
        # from the base's chain to the claimed form.
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json": claim_rec("tools/x.py", 200),
                                 "raise--b.json": claim_rec("tools/x.py", 250)}},
            head_groups=[[gclaim(to=200), gclaim(to=250)]])
        self.assertEqual(found, [])

    def test_staged_growth_claims_short_of_the_move_fail(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json": claim_rec("tools/x.py", 250)}},
            head_groups=[[gclaim(to=200)]])
        self.assertTrue(any("claims must cover the move" in p
                            for p in found), found)

    def test_a_growth_claim_for_no_standing_entry_fails(self):
        same = {"payload": [E("tools/x.py", 100)]}
        found = verdict(fc_base=same, fc_head=same,
                        head_groups=[[gclaim(path="tools/y.py", to=50)]])
        self.assertTrue(any("names no entry standing" in p for p in found),
                        found)

    def test_a_record_file_edited_in_a_branch_fails(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)],
                     "records": {"bank--a.json": bank_rec("tools/x.py", 100)}},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"bank--a.json": bank_rec("tools/x.py", 150)}})
        self.assertTrue(any("was edited" in p for p in found), found)

    def test_a_record_file_removed_in_a_branch_fails(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)],
                     "records": {"bank--a.json": bank_rec("tools/x.py", 100)}},
            fc_head={"payload": [E("tools/x.py", 100)]})
        self.assertTrue(any("was removed" in p for p in found), found)

    def test_a_resolve_claim_is_refused(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"resolve--a.json":
                                 claim_rec("tools/x.py", 200, kind="resolve")}})
        self.assertTrue(any("cannot stand as a claim" in p for p in found),
                        found)

    def test_a_claim_for_the_wrong_baseline_is_refused(self):
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json":
                                 claim_rec("tools/x.py", 200, baseline=DOCS)}})
        self.assertTrue(any("whose records it stands among" in p
                            for p in found), found)


class TheLandingForm(unittest.TestCase):
    def base(self):
        return {"payload": [E("tools/x.py", 100)],
                "records": {"bank--a.json": bank_rec("tools/x.py", 100),
                            "claim--b.json": claim_rec("tools/x.py", 200)}}

    def head(self):
        genesis = bank_rec("tools/x.py", 100)
        return {"payload": [E("tools/x.py", 200)],
                "records": {"bank--a.json": genesis,
                            "raise--c.json": chained(
                                claim_rec("tools/x.py", 200),
                                [bp.record_digest(genesis)])}}

    def test_the_landing_act_passes_whole(self):
        found = verdict(fc_base=self.base(), fc_head=self.head(),
                        base_groups=[[gclaim()]],
                        head_groups=[[record()]])
        self.assertEqual(found, [])

    def test_a_claim_left_standing_at_a_landing_fails(self):
        found = verdict(
            fc_base=self.base(),
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": self.base()["records"]},
            base_groups=[[gclaim()]], head_groups=[[record()]])
        self.assertTrue(any("no chained record in this landing" in p
                            for p in found), found)
        self.assertTrue(any("stands unchained at the head" in p
                            for p in found), found)

    def test_an_unassembled_growth_claim_at_a_landing_fails(self):
        found = verdict(fc_base=self.base(), fc_head=self.head(),
                        base_groups=[[gclaim()]],
                        head_groups=[[gclaim()]])
        self.assertTrue(any("stands unassembled at the head of a landing"
                            in p for p in found), found)

    def test_a_landing_record_that_does_not_chain_fails(self):
        found = verdict(fc_base=self.base(), fc_head=self.head(),
                        base_groups=[[gclaim()]],
                        head_groups=[[record(frm=150)]])
        self.assertTrue(any("do not chain across" in p for p in found),
                        found)

    def test_the_migration_shape_passes(self):
        # Records arriving on a tree that stood in file form:
        # the fold of the records is the standing payload, and
        # the JSON is its materialization — the shape this
        # form's own adoption lands in.
        found = verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"bank--a.json": bank_rec("tools/x.py", 100)}})
        self.assertEqual(found, [])


class TheLandingHeadJudgment(unittest.TestCase):
    """Issues #3053/#3069: the landing judged in the
    landing-head mode — the pawl recomputes the growth
    assembly outright and claims it on exact agreement,
    and judges the records chain in the machinery's form:
    the added records a single-after chain from each
    entry's standing head, in the order they stand, the
    final record carrying the entry's landed raises
    whole. The machinery's own chainings pass in either
    order — canonical, or the branch's history order; a
    composition, a truncation, or a hand-chained growth
    record is refused with the record named."""

    def base(self, *claims):
        records = {"bank--a.json": bank_rec("tools/x.py", 100)}
        for i, claim in enumerate(claims):
            records[f"claim--{i}.json"] = claim
        return {"payload": [E("tools/x.py", 100)], "records": records}

    def test_claims_chained_in_the_machinerys_order_pass(self):
        genesis = bank_rec("tools/x.py", 100)
        first = claim_rec("tools/x.py", 200)
        second = claim_rec("tools/x.py", 300)
        chained_first = chained(first, [bp.record_digest(genesis)])
        chained_second = chained(second,
                                 [bp.record_digest(chained_first)])
        found = verdict(
            fc_base=self.base(first, second),
            fc_head={"payload": [E("tools/x.py", 300)],
                     "records": {"bank--a.json": genesis,
                                 "raise--1.json": chained_first,
                                 "raise--2.json": chained_second}},
            base_groups=[[gclaim(to=200), gclaim(to=300)]],
            head_groups=[[record(frm=100, to=200),
                          record(frm=200, to=300)]])
        self.assertEqual(found, [])

    def test_claims_chained_in_history_order_pass(self):
        # The store's successive saves write history order,
        # which canonical re-chaining does not reproduce:
        # under issue #3053's recomputation this standing
        # refused — the false positive PR #3061's head
        # priced (issue #3069). Judged as the chain it
        # stands in, it passes.
        genesis = bank_rec("tools/x.py", 100)
        first = claim_rec("tools/x.py", 200)
        second = claim_rec("tools/x.py", 300)
        saved_first = chained(second, [bp.record_digest(genesis)])
        saved_second = chained(first, [bp.record_digest(saved_first)])
        found = verdict(
            fc_base=self.base(first, second),
            fc_head={"payload": [E("tools/x.py", 200)],
                     "records": {"bank--a.json": genesis,
                                 "raise--1.json": saved_first,
                                 "raise--2.json": saved_second}},
            base_groups=[[gclaim(to=200)]],
            head_groups=[[record(frm=100, to=200)]])
        self.assertEqual(found, [])

    def test_a_resolve_record_at_a_landing_is_refused(self):
        # The DD #2993 form: the seat's hand-authored resolve
        # chaining the head its own composition left. The
        # landing store's chaining writes no resolve.
        genesis = bank_rec("tools/x.py", 100)
        rise = claim_rec("tools/x.py", 200)
        chained_rise = chained(rise, [bp.record_digest(genesis)])
        resolve = {"baseline": FC, "kind": "resolve",
                   "key": {"path": "tools/x.py"},
                   "after": [bp.record_digest(chained_rise)],
                   "entry": E("tools/x.py", 200)}
        found = verdict(
            fc_base=self.base(rise),
            fc_head={"payload": [E("tools/x.py", 200)],
                     "records": {"bank--a.json": genesis,
                                 "raise--1.json": chained_rise,
                                 "resolve--1.json": resolve}},
            base_groups=[[gclaim()]],
            head_groups=[[record()]])
        self.assertTrue(
            any("resolve record for tools/x.py" in p and "re-forms" in p
                for p in found), found)

    def test_a_claim_the_landing_leaves_unchained_is_named(self):
        # A standing claim the landing act does not chain
        # is refused by the landing lines: no chained
        # record in the landing carries its decision.
        genesis = bank_rec("tools/x.py", 100)
        first = claim_rec("tools/x.py", 200)
        second = claim_rec("tools/x.py", 300)
        wrong = chained(second, [bp.record_digest(genesis)])
        found = verdict(
            fc_base=self.base(first, second),
            fc_head={"payload": [E("tools/x.py", 300)],
                     "records": {"bank--a.json": genesis,
                                 "raise--1.json": wrong}},
            base_groups=[[gclaim(to=300)]],
            head_groups=[[record(frm=100, to=300)]])
        self.assertTrue(
            any("no chained record in this landing carries "
                "its decision" in p for p in found), found)

    def test_a_growth_record_the_assembly_does_not_produce(self):
        genesis = bank_rec("tools/x.py", 100)
        rise = claim_rec("tools/x.py", 300)
        chained_rise = chained(rise, [bp.record_digest(genesis)])
        hand = [record(frm=150, to=200, reason="r1"),
                record(frm=200, to=300, reason="r2")]
        found = verdict(
            fc_base=self.base(rise),
            fc_head={"payload": [E("tools/x.py", 300)],
                     "records": {"bank--a.json": genesis,
                                 "raise--1.json": chained_rise}},
            base_groups=[[gclaim(to=200, reason="r1"),
                          gclaim(to=300, reason="r2")]],
            head_groups=[hand])
        self.assertTrue(
            any("not the landing assembly's output" in p
                for p in found), found)

    def sediment(self):
        """PR #3061's sediment, composed from its records'
        shapes (issue #3069): a docs entry whose base head
        carries four raises steps, the last two a crossing
        landing's; the long-lived branch's successive saves
        wrote two records — A, composed from the branch's
        stale entry (the crossing steps missing, the
        stage's step appended at the stale value), and B,
        composed whole over the merged tree (the crossing
        steps carried in, the stage's step after them).
        Both carry the entry's final bytes."""
        path = "docs/guide.md"
        s1 = step(None, 1000, "#2937")
        s2 = step(1000, 2000, "#2937")
        cross1 = step(2000, 2100, "#3035")
        cross2 = step(2100, 2200, "#3051")
        stage = step(2000, 3000, "#1794")
        base_entry = dentry(path, 2200, [s1, s2, cross1, cross2])
        genesis = chained(drec(path, base_entry, kind="bank"), [])
        rec_a = chained(
            drec(path, dentry(path, 3000, [s1, s2, stage])),
            [bp.record_digest(genesis)])
        rec_b = chained(
            drec(path, dentry(path, 3000,
                              [s1, s2, cross1, cross2, stage])),
            [bp.record_digest(rec_a)])
        base = {"payload": [base_entry],
                "records": {"bank--a.json": genesis}}
        return path, base, genesis, rec_a, rec_b

    def test_the_3061_sediment_passes(self):
        # The specimen that indicted the recomputation:
        # the branch's two records stand in save order,
        # their weights tied, the digest order reversed —
        # judged as the chain they stand in, with the
        # closing record carrying the landed history
        # whole, the landing passes.
        path, base, genesis, rec_a, rec_b = self.sediment()
        found = verdict(
            docs_base=base,
            docs_head={"payload": [rec_b["entry"]],
                       "records": {"bank--a.json": genesis,
                                   "raise--a.json": rec_a,
                                   "raise--b.json": rec_b}},
            base_groups=[[gclaim(path=path, to=3000, baseline=DOCS)]],
            head_groups=[[record(path=path, frm=2200, to=3000,
                                 baseline=DOCS)]])
        self.assertEqual(found, [])

    def test_the_lone_truncator_is_refused(self):
        # The sediment's record A standing alone as the
        # entry's only added record: a well-formed chain
        # whose closing entry drops the crossing steps
        # from the landed history. The recomputation
        # produced it exactly and passed it; the history
        # guard refuses it.
        path, base, genesis, rec_a, rec_b = self.sediment()
        found = verdict(
            docs_base=base,
            docs_head={"payload": [rec_a["entry"]],
                       "records": {"bank--a.json": genesis,
                                   "raise--a.json": rec_a}},
            base_groups=[[gclaim(path=path, to=3000, baseline=DOCS)]],
            head_groups=[[record(path=path, frm=2200, to=3000,
                                 baseline=DOCS)]])
        self.assertTrue(
            any("does not carry the entry's landed history "
                "whole" in p for p in found), found)

    def test_the_2993_form_is_refused(self):
        # DD #2993's fork form, both halves standing: a
        # hand-authored resolve over the chain, and a
        # growth record carrying a from the assembly does
        # not assign (its hand-chained 67339 against the
        # assembly's 67336, in the specimen's own figures'
        # shape). The cured mode refuses it on both.
        genesis = bank_rec("tools/x.py", 100)
        rise = claim_rec("tools/x.py", 200)
        chained_rise = chained(rise, [bp.record_digest(genesis)])
        resolve = {"baseline": FC, "kind": "resolve",
                   "key": {"path": "tools/x.py"},
                   "after": [bp.record_digest(chained_rise)],
                   "entry": E("tools/x.py", 200)}
        found = verdict(
            fc_base=self.base(rise),
            fc_head={"payload": [E("tools/x.py", 200)],
                     "records": {"bank--a.json": genesis,
                                 "raise--1.json": chained_rise,
                                 "resolve--1.json": resolve}},
            base_groups=[[gclaim()]],
            head_groups=[[record(frm=150)]])
        self.assertTrue(
            any("resolve record for tools/x.py" in p and "re-forms" in p
                for p in found), found)
        self.assertTrue(
            any("not the landing assembly's output" in p
                for p in found), found)


class LandingMovesOnAFileFormTree(unittest.TestCase):
    """A tree whose records do not stand yet (the base this
    form's adoption is judged against) is judged in the
    landing shape on its JSON moves, as the pawl always has."""

    def test_upward_resave_without_a_record_fails(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 100)]},
                        fc_head={"payload": [E("tools/x.py", 200)]})
        self.assertTrue(any("rose 100 -> 200" in p for p in found), found)

    def test_upward_resave_with_a_matching_record_passes(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 100)]},
                        fc_head={"payload": [E("tools/x.py", 200)]},
                        head_groups=[[record()]])
        self.assertEqual(found, [])

    def test_a_record_for_another_baseline_does_not_cover(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 100)]},
                        fc_head={"payload": [E("tools/x.py", 200)]},
                        head_groups=[[record(baseline=DOCS)]])
        self.assertTrue(any("rose 100 -> 200" in p for p in found), found)

    def test_a_record_with_the_wrong_to_does_not_cover(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 100)]},
                        fc_head={"payload": [E("tools/x.py", 200)]},
                        head_groups=[[record(to=250)]])
        self.assertTrue(any("do not chain across" in p for p in found),
                        found)

    def test_the_docs_baseline_is_judged_too(self):
        found = verdict(docs_base={"payload": [E("README.md", 100)]},
                        docs_head={"payload": [E("README.md", 200)]})
        self.assertTrue(any("rose 100 -> 200" in p for p in found), found)

    def test_new_entry_without_a_record_fails(self):
        found = verdict(fc_base={"payload": []},
                        fc_head={"payload": [E("tools/x.py", 200)]})
        self.assertTrue(any("new entry" in p for p in found), found)

    def test_new_entry_with_a_record_passes(self):
        found = verdict(fc_base={"payload": []},
                        fc_head={"payload": [E("tools/x.py", 200)]},
                        head_groups=[[record(frm=None)]])
        self.assertEqual(found, [])

    def test_downward_resave_passes_bare(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 200)]},
                        fc_head={"payload": [E("tools/x.py", 100)]})
        self.assertEqual(found, [])

    def test_a_vanished_entry_passes_bare(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 200)]},
                        fc_head={"payload": []})
        self.assertEqual(found, [])

    def test_no_change_passes(self):
        same = {"payload": [E("tools/x.py", 200)]}
        self.assertEqual(verdict(fc_base=same, fc_head=same), [])

    def test_a_deleted_baseline_fails(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 200)]},
                        fc_head={"json_text": None})
        self.assertTrue(any("does not stand in this change" in p
                            for p in found), found)


class TheGrowthRecordsStanding(unittest.TestCase):
    def test_an_edited_historical_record_fails(self):
        same = {"payload": [E("tools/x.py", 100)]}
        found = verdict(fc_base=same, fc_head=same,
                        base_groups=[[record()]],
                        head_groups=[[record(reason="a quieter story")]])
        self.assertTrue(any("edited or removed" in p for p in found),
                        found)

    def test_a_removed_historical_record_fails(self):
        same = {"payload": [E("tools/x.py", 100)]}
        found = verdict(fc_base=same, fc_head=same,
                        base_groups=[[record()]], head_groups=[[]],
                        ledger=[])
        self.assertTrue(any("edited or removed" in p for p in found),
                        found)


class TheLedger(unittest.TestCase):
    def test_a_hand_carried_ledger_record_fails(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 100)]},
                        fc_head={"payload": [E("tools/x.py", 200)]},
                        ledger=[record()])
        self.assertTrue(any("rose 100 -> 200" in p for p in found), found)
        self.assertTrue(any("differs from the ledger at the base"
                            in p for p in found), found)

    def test_a_branch_rendered_ledger_fails(self):
        found = verdict(fc_base={"payload": [E("tools/x.py", 100)]},
                        fc_head={"payload": [E("tools/x.py", 200)]},
                        head_groups=[[record()]], ledger=[record()])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])
        self.assertIn("does not carry the ledger", found[0])

    def test_any_ledger_change_fails_even_a_well_formed_one(self):
        same = {"payload": [E("tools/x.py", 100)]}
        found = verdict(fc_base=same, fc_head=same, ledger=[record()])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])

    def test_a_deleted_ledger_fails(self):
        same = {"payload": [E("tools/x.py", 100)]}
        found = verdict(fc_base=same, fc_head=same, base_groups=[],
                        base_ledger=[record()], ledger=[])
        self.assertEqual(len(found), 1)
        self.assertIn("differs from the ledger at the base", found[0])


class TheRender(unittest.TestCase):
    """The landing render (issue #2256): with the ledger texts
    read, a change whose surface stands as it stood at the base
    and whose ledger is the byte-exact render of the base's
    growth records passes — and a landing may carry the render
    of its own head's records. Every other ledger a change
    carries falls back to a refusal."""

    def judge(self, *, base_groups=(), head_groups=None, base_ledger,
              ledger, base_text, head_text, fc_base=None, fc_head=None):
        same = {"payload": [E("tools/x.py", 100)]}
        head_groups = ([list(g) for g in head_groups]
                       if head_groups is not None
                       else [list(g) for g in base_groups])
        return bp.check(make_banks(fc_base or same),
                        make_banks(fc_head or same),
                        [list(g) for g in base_groups], head_groups,
                        base_ledger, ledger,
                        base_ledger_text=base_text,
                        head_ledger_text=head_text)

    def test_the_exact_render_passes(self):
        stood = record()
        self.assertEqual(self.judge(
            base_groups=[[stood]], base_ledger=[], ledger=[stood],
            base_text=bp._render_text([]),
            head_text=bp._render_text([stood])), [])

    def test_a_hand_altered_byte_refuses(self):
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

    def test_a_render_carried_by_a_landing_passes(self):
        # The render bundled with the landing's own move: the
        # ledger is the byte-exact render of the head's growth
        # records, which is the one form a landing may carry.
        old = record(path="tools/z.py", frm=5, to=9)
        found = self.judge(
            base_groups=[[old]], head_groups=[[old, record()]],
            base_ledger=[old], ledger=[old, record()],
            fc_head={"payload": [E("tools/x.py", 200)]},
            base_text=bp._render_text([old]),
            head_text=bp._render_text([old, record()]))
        self.assertEqual(found, [])

    def test_a_render_bundled_with_new_growth_records_refuses(self):
        # No baseline move, but the growth records moved: not
        # the render shape, and no landing act — the ledger a
        # change carries in this shape is refused (#2211).
        old = record(path="tools/z.py", frm=5, to=9)
        found = self.judge(
            base_groups=[[old]], head_groups=[[old, record()]],
            base_ledger=[old], ledger=[old, record()],
            base_text=bp._render_text([old]),
            head_text=bp._render_text([old, record()]))
        self.assertTrue(any("does not carry the ledger" in p
                            for p in found), found)

    def test_a_render_from_stale_growth_records_refuses(self):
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


class TheMigrationOfTheLedger(unittest.TestCase):
    def test_history_carried_into_growth_records_needs_no_move(self):
        same = {"payload": [E("tools/x.py", 100)]}
        stood = record()
        self.assertEqual(
            verdict(fc_base=same, fc_head=same, base_groups=[],
                    head_groups=[[stood]], base_ledger=[stood],
                    ledger=[stood]), [])

    def test_a_carried_record_invented_beyond_the_ledger_fails(self):
        same = {"payload": [E("tools/x.py", 100)]}
        stood = record()
        found = verdict(fc_base=same, fc_head=same, base_groups=[],
                        head_groups=[[stood, gclaim(path="tools/y.py",
                                                     to=2)]],
                        base_ledger=[stood], ledger=[stood])
        self.assertTrue(any("names no entry standing" in p
                            for p in found), found)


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

    def test_a_standing_claim_is_named(self):
        banks = make_banks(fc={"payload": [E("tools/x.py", 100)],
                               "records": {"bank--a.json":
                                           bank_rec("tools/x.py", 100),
                                           "claim--b.json":
                                           claim_rec("tools/x.py", 200)}})
        found = bp.check_landed([[]], [], head_banks=banks)
        self.assertTrue(any("claim(s) stand unchained" in p
                            for p in found), found)

    def test_a_standing_claim_is_the_permitted_lag_pre_carry(self):
        banks = make_banks(fc={"payload": [E("tools/x.py", 100)],
                               "records": {"bank--a.json":
                                           bank_rec("tools/x.py", 100),
                                           "claim--b.json":
                                           claim_rec("tools/x.py", 200)}})
        lag = []
        found = bp.check_landed([[]], [], allow_unrendered=True,
                                head_banks=banks, lag=lag)
        self.assertEqual(found, [])
        self.assertTrue(any("stand unchained" in line for line in lag),
                        lag)

    def test_a_stale_materialization_is_named(self):
        banks = make_banks(fc={"payload": [E("tools/x.py", 150)],
                               "records": {"bank--a.json":
                                           bank_rec("tools/x.py", 100)}})
        found = bp.check_landed([[]], [], head_banks=banks)
        self.assertTrue(any("not the fold of its records" in p
                            for p in found), found)

    def test_an_unassembled_growth_claim_is_named(self):
        claim = gclaim()
        found = bp.check_landed([[claim]], [claim])
        self.assertEqual(len(found), 1)
        self.assertIn("stands unassembled", found[0])


class TheLandedReadOnTheStandingTree(unittest.TestCase):
    """The standing tree itself, read whole, in the form it
    stands. In the records form: the migration's records
    (design/baseline-growth.d/0000-ledger.json) and every
    landed growth record stand in the committed ledger, and
    the ledger is their render — the state the landed read
    must pass, or it would fail every landing. A branch
    carrying growth records not yet landed (issue #2211) is
    the one permitted difference: its records stand
    unrendered — and, in this form, unassembled — until the
    landing act, so the bare read may name only those, and
    the read with the lag permitted passes whole. In the
    database form (issue #3230): the tree carries the
    renders, and the landed read judges them whole — the
    populations' fidelity was digest-proved at the
    crossing, and their correspondence to the database's
    rows is the weekly consolidation act's seat-side read."""

    def _ledger(self):
        ledger, problem = bp.parse_records(
            (REPO / bp.LEDGER).read_text(encoding="utf-8-sig"), bp.LEDGER)
        self.assertEqual(problem, "")
        return ledger

    def test_the_standing_tree_passes_whole(self):
        groups, problems = bp._head_groups()
        self.assertEqual(problems, [])
        ledger = self._ledger()
        if not (REPO / bp.GROWTH_RECORD_DIR).is_dir():
            banks = {rel: bp._head_bank(rel) for rel in bp.BASELINES}
            self.assertEqual(
                bp.check_landed(
                    groups, ledger, head_banks=banks,
                    head_ledger_text=bp._head_exact(bp.LEDGER),
                    records_form=False), [])
            return
        self.assertEqual(
            bp.check_landed(groups, ledger, allow_unrendered=True), [])
        for problem in bp.check_landed(groups, ledger):
            self.assertTrue(
                "but not in the ledger" in problem
                or "stands unassembled" in problem, problem)

    def test_the_migrations_records_stand_in_the_ledger(self):
        migration_file = REPO / bp.GROWTH_RECORD_DIR / "0000-ledger.json"
        if not migration_file.is_file():
            # The database form (issue #3230): the migration's
            # records stand as rows in baselines_depthdriver;
            # their tree-side trace is this render, judged
            # whole — every record grammar-clean, the text
            # the render's canonical text of its records.
            ledger = self._ledger()
            self.assertTrue(ledger)
            for rec in ledger:
                self.assertEqual(bp._record_problem(rec), "", rec)
            text = (REPO / bp.LEDGER).read_text(encoding="utf-8")
            self.assertEqual(text, bp._render_text(ledger))
            return
        migration, problem = bp.parse_records(
            migration_file.read_text(encoding="utf-8-sig"),
            "0000-ledger.json")
        self.assertEqual(problem, "")
        self.assertTrue(migration)
        ledger_canons = {bp._canon(r) for r in self._ledger()}
        for rec in migration:
            self.assertIn(bp._canon(rec), ledger_canons, rec)


class TheRecordsGrammarAndFold(unittest.TestCase):
    def test_the_digest_is_the_canonical_identity(self):
        rec = claim_rec("tools/x.py", 200)
        shuffled = {"entry": rec["entry"], "key": rec["key"],
                    "kind": rec["kind"], "baseline": rec["baseline"]}
        self.assertEqual(bp.record_digest(rec), bp.record_digest(shuffled))

    def test_the_fold_chains_bank_and_raise(self):
        genesis = bank_rec("tools/x.py", 100)
        raise_rec = chained(claim_rec("tools/x.py", 200),
                            [bp.record_digest(genesis)])
        chain, claimed, problem = bp.fold_records([genesis, raise_rec])
        self.assertEqual(problem, "")
        self.assertEqual(chain, [E("tools/x.py", 200)])
        self.assertEqual(claimed, [E("tools/x.py", 200)])

    def test_a_claim_applies_over_the_chain(self):
        chain, claimed, problem = bp.fold_records(
            [bank_rec("tools/x.py", 100), claim_rec("tools/x.py", 200)])
        self.assertEqual(problem, "")
        self.assertEqual(chain, [E("tools/x.py", 100)])
        self.assertEqual(claimed, [E("tools/x.py", 200)])

    def test_a_fork_refuses(self):
        genesis = bank_rec("tools/x.py", 100)
        digest = bp.record_digest(genesis)
        a = chained(claim_rec("tools/x.py", 200), [digest])
        b = chained(claim_rec("tools/x.py", 300), [digest])
        _, _, problem = bp.fold_records([genesis, a, b])
        self.assertIn("fork", problem)

    def test_payload_text_is_the_materialized_form(self):
        payload = [E("tools/x.py", 100)]
        self.assertEqual(bp.payload_text(payload),
                         json.dumps(payload, indent=2) + "\n")
        self.assertEqual(bp.payload_text([]), "[]\n")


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


class TheTipJudgment(unittest.TestCase):
    """Issue #3095, slice 1: a head containing the base ref's
    tip is judged as a landing head. A change that moves the
    pawl's surface there stands in the landing form whatever
    its shape — its claims judged chained and assembled, its
    ledger the render of its head's records — while the same
    change short of the tip keeps the branch form exactly,
    and a change moving nothing in the surface (the render
    itself included) is judged as before."""

    def claims(self, *, tip):
        return verdict(
            fc_base={"payload": [E("tools/x.py", 100)]},
            fc_head={"payload": [E("tools/x.py", 100)],
                     "records": {"raise--a.json":
                                 claim_rec("tools/x.py", 200)}},
            head_groups=[[gclaim()]], tip=tip)

    def test_claims_at_the_tip_are_judged_in_the_landing_form(self):
        found = self.claims(tip=True)
        self.assertTrue(any("unchained" in p for p in found), found)
        self.assertTrue(any("unassembled" in p for p in found), found)

    def test_the_same_claims_short_of_the_tip_pass_in_branch_form(self):
        self.assertEqual(self.claims(tip=False), [])

    def landing(self, *, tip, ledger, head_text):
        form = TheLandingForm()
        return verdict(fc_base=form.base(), fc_head=form.head(),
                       base_groups=[[gclaim()]],
                       head_groups=[[record()]],
                       ledger=ledger,
                       base_text=bp._render_text([gclaim()]),
                       head_text=head_text, tip=tip)

    def test_a_composed_landing_at_the_tip_passes_whole(self):
        self.assertEqual(
            self.landing(tip=True, ledger=[record()],
                         head_text=bp._render_text([record()])), [])

    def test_an_unrendered_ledger_at_the_tip_is_refused(self):
        found = self.landing(tip=True, ledger=[gclaim()],
                             head_text=bp._render_text([gclaim()]))
        self.assertEqual(len(found), 1, found)
        self.assertIn("stands unrendered at the tip", found[0])
        self.assertIn("baseline_growth.py --write", found[0])

    def test_the_render_only_change_at_the_tip_keeps_its_judgment(self):
        stood = record()
        same = {"payload": [E("tools/x.py", 100)]}
        found = bp.check(make_banks(same), make_banks(same),
                         [[stood]], [[stood]], [], [stood],
                         base_ledger_text=bp._render_text([]),
                         head_ledger_text=bp._render_text([stood]),
                         head_contains_base=True)
        self.assertEqual(found, [])


def db_bank(rel, payload):
    """A bank standing in the database form: no record
    files, the baseline standing as its render."""
    return bank(rel, payload=payload, records={})


def db_banks(fc_payload=(), docs_payload=()):
    return {FC: db_bank(FC, list(fc_payload)),
            DOCS: db_bank(DOCS, list(docs_payload))}


class TheDatabaseForm(unittest.TestCase):
    """Issue #3230: the populations crossed to
    baselines_depthdriver and the tree carries the renders.
    The pawl judges the renders and the change's shape; the
    renders' correspondence to the database's rows is the
    weekly consolidation act's seat-side read, not a
    tree-side judgement."""

    def test_the_cutover_shape_passes_whole(self):
        stood = record()
        base = make_banks(fc={"payload": [E("tools/x.py", 100)],
                              "records": {"bank--a.json":
                                          bank_rec("tools/x.py", 100)}})
        head = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check(base, head, [[stood]], [], [stood], [stood],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([stood]),
                         head_records_form=False)
        self.assertEqual(found, [])

    def test_the_cutover_carries_the_unassembled_claims(self):
        # PR #3219's hand merge left claims standing in the
        # fragments the fold never assembled; the crossing
        # carries them as the database carries them.
        claim = {"baseline": FC, "path": "tools/x.py", "to": 200,
                 "reason": "the wiring this change adds",
                 "issue": "#3213"}
        base = make_banks(fc={"payload": [E("tools/x.py", 100)],
                              "records": {"bank--a.json":
                                          bank_rec("tools/x.py", 100)}})
        head = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check(base, head, [[claim]], [], [], [claim],
                         base_ledger_text=bp._render_text([]),
                         head_ledger_text=bp._render_text([claim]),
                         head_records_form=False)
        self.assertEqual(found, [])

    def test_a_record_dropped_by_the_crossing_is_named(self):
        stood = record()
        base = make_banks(fc={"payload": [E("tools/x.py", 100)],
                              "records": {"bank--a.json":
                                          bank_rec("tools/x.py", 100)}})
        head = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check(base, head, [[stood]], [], [stood], [],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([]),
                         head_records_form=False)
        self.assertTrue(any("tools/x.py 100 -> 200" in p
                            and "carries the population whole" in p
                            for p in found), found)

    def test_a_record_beyond_the_crossing_is_named(self):
        stood = record()
        extra = record(path="tools/y.py", frm=None, to=50)
        base = make_banks(fc={"payload": [E("tools/x.py", 100)],
                              "records": {"bank--a.json":
                                          bank_rec("tools/x.py", 100)}})
        head = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check(base, head, [[stood]], [],
                         [stood], [stood, extra],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([stood, extra]),
                         head_records_form=False)
        self.assertTrue(any("tools/y.py" in p for p in found), found)

    def test_the_crossing_moves_no_entry(self):
        stood = record()
        base = make_banks(fc={"payload": [E("tools/x.py", 100)],
                              "records": {"bank--a.json":
                                          bank_rec("tools/x.py", 100)}})
        head = db_banks(fc_payload=[E("tools/x.py", 150)])
        found = bp.check(base, head, [[stood]], [], [stood], [stood],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([stood]),
                         head_records_form=False)
        self.assertTrue(any("the crossing moves no entry" in p
                            for p in found), found)

    def test_a_database_form_change_in_render_form_passes(self):
        stood = record()
        grown = record(path="tools/y.py", frm=200, to=260)
        base = db_banks(fc_payload=[E("tools/x.py", 100)])
        head = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check(base, head, [], [], [stood], [stood, grown],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([stood, grown]),
                         base_records_form=False,
                         head_records_form=False)
        self.assertEqual(found, [])

    def test_a_database_form_change_out_of_render_form_fails(self):
        stood = record()
        base = db_banks(fc_payload=[E("tools/x.py", 100)])
        head = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check(base, head, [], [], [stood], [stood],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=json.dumps([stood], indent=2),
                         base_records_form=False,
                         head_records_form=False)
        self.assertTrue(any("not the render's canonical text" in p
                            for p in found), found)

    def test_a_deleted_render_fails(self):
        stood = record()
        base = db_banks(fc_payload=[E("tools/x.py", 100)])
        head = {FC: bank(FC, records={}, json_text=None),
                DOCS: db_bank(DOCS, [])}
        found = bp.check(base, head, [], [], [stood], [stood],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([stood]),
                         base_records_form=False,
                         head_records_form=False)
        self.assertTrue(any("does not stand" in p for p in found),
                        found)

    def test_the_retired_form_returning_is_refused(self):
        stood = record()
        base = db_banks(fc_payload=[E("tools/x.py", 100)])
        head = make_banks(fc={"payload": [E("tools/x.py", 100)],
                              "records": {"claim--a.json":
                                          claim_rec("tools/x.py", 200)}})
        found = bp.check(base, head, [], [[gclaim()]], [stood], [stood],
                         base_ledger_text=bp._render_text([stood]),
                         head_ledger_text=bp._render_text([stood]),
                         base_records_form=False)
        self.assertTrue(any("the file form retired" in p
                            for p in found), found)

    def test_the_landed_database_form_passes_whole(self):
        stood = record()
        banks = db_banks(fc_payload=[E("tools/x.py", 100)])
        self.assertEqual(
            bp.check_landed([], [stood], head_banks=banks,
                            head_ledger_text=bp._render_text([stood]),
                            records_form=False),
            [])

    def test_a_hand_edited_render_is_named_in_the_landed_read(self):
        stood = record()
        banks = {FC: bank(FC, payload=[E("tools/x.py", 100)],
                          records={},
                          json_text=json.dumps([E("tools/x.py", 100)])),
                 DOCS: db_bank(DOCS, [])}
        found = bp.check_landed([], [stood], head_banks=banks,
                                head_ledger_text=bp._render_text([stood]),
                            records_form=False)
        self.assertTrue(any("not the render's canonical "
                            "materialization" in p for p in found),
                        found)

    def test_a_broken_ledger_record_is_named_in_the_landed_read(self):
        broken = record(issue="no-issue-named")
        banks = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check_landed([], [broken], head_banks=banks,
                                head_ledger_text=bp._render_text([broken]),
                                records_form=False)
        self.assertTrue(any("cannot stand" in p for p in found),
                        found)

    def test_a_missing_ledger_is_named_in_the_landed_read(self):
        banks = db_banks(fc_payload=[E("tools/x.py", 100)])
        found = bp.check_landed([], [], head_banks=banks,
                                head_ledger_text=None,
                                records_form=False)
        self.assertTrue(any("does not stand" in p for p in found),
                        found)


if __name__ == "__main__":
    unittest.main()
