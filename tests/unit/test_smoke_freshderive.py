"""The fresh derivation (issue #1978): the smoke cases derived by
the checkout's current code, read across a process boundary by a
process whose own code may be older. The crossing must be exact —
the fingerprints a rebuilt case carries are the ones the far
side's code computed, and a rebuilt case must read a ledger entry
exactly as the case it was derived from reads it — and an
unreadable crossing must refuse in plain words, never degrade
into an empty or partial case list a surface would compute with.
"""

from __future__ import annotations

import json
import unittest

from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import coverage as coverage_mod
from depthdriver.smoke import freshderive


class FreshDerivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()

    def test_round_trip_preserves_the_cases(self):
        text = freshderive.dump_cases()
        rebuilt = freshderive.load_cases(text)
        self.assertEqual([c.id for c in rebuilt],
                         [c.id for c in self.cases])
        for mine, theirs in zip(self.cases, rebuilt):
            self.assertEqual(theirs.fingerprint, mine.fingerprint, mine.id)
            self.assertEqual(theirs.judge, mine.judge, mine.id)
            self.assertEqual(theirs.workflows, mine.workflows, mine.id)
            self.assertEqual(theirs.models, mine.models, mine.id)
            self.assertEqual(theirs.skip, mine.skip, mine.id)
            # The crossing is exact in JSON shape: a rebuilt case's
            # record renders identically to the record it was
            # rebuilt from — nested tuples in the run record and
            # the parts ride as lists, the shape the ledger stores
            # them in, and JSON renders the two sequences the same.
            self.assertEqual(
                json.dumps(freshderive.case_to_dict(theirs),
                           default=str, sort_keys=True),
                json.dumps(freshderive.case_to_dict(mine),
                           default=str, sort_keys=True), mine.id)

    def test_a_rebuilt_case_reads_a_ledger_entry_as_its_own(self):
        rebuilt = freshderive.load_cases(freshderive.dump_cases())
        by_id = {c.id: c for c in rebuilt}
        case = self.cases[0]
        doc = {"cases": {case.id: {"fingerprint": case.fingerprint,
                                   "verdict": "pass",
                                   "request": {"prompt": "x"}}}}
        self.assertEqual(coverage_mod.case_state(by_id[case.id], doc),
                         coverage_mod.case_state(case, doc))
        doc["cases"][case.id]["fingerprint"] = "0" * 16
        self.assertEqual(coverage_mod.case_state(by_id[case.id], doc),
                         "stale")

    def test_derive_fresh_reads_this_checkout(self):
        """The subprocess route against the real tree: the cases it
        brings back are this checkout's cases, fingerprint for
        fingerprint — the route the studio's freshness clock takes
        when its checkout has moved under it."""
        fresh = freshderive.derive_fresh()
        self.assertEqual({c.id: c.fingerprint for c in fresh},
                         {c.id: c.fingerprint for c in self.cases})

    def test_load_cases_refuses_what_is_not_a_case_list(self):
        for bad in ("", "not json", "{}", "[1, 2]", '[{"nope": 1}]'):
            with self.assertRaises(freshderive.FreshDerivationError, msg=bad):
                freshderive.load_cases(bad)


if __name__ == "__main__":
    unittest.main()
