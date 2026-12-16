"""The two Smoke surfaces present the same pools (issue #2005).

The review queue's split — eyes, reviewed, known issues, flagged,
dispositioned — is bucketing logic that lives on both Smoke surfaces:
the old page's smoke_categories.js and the SPA's categories.ts. The
person's verdict and flag used to be re-derived from the notes by
each surface, in two hand-mirrored copies of the coverage layer's
accounting, and the copies fell out of step: the SPA's Known-issues
pool did not exclude a person-fail case where the old page's did, so
a parked case that stood failed on a person's word sat in Known
issues on one surface and in Reviewed on the other, and the pools
the two surfaces presented were not the same pools.

The settlement: the verdict and the flag are read from the row,
where the coverage layer's one accounting (coverage.person_fail /
coverage.person_flag) put them when the payload was built — one
derivation, read by both surfaces. These tests drive both surfaces'
modules under node over one fabricated population whose rows carry
their person_fail / person_flag exactly as the payload carries them
(computed here by the coverage layer's own functions), and hold the
surfaces to identical standings on every row, the person-fail cases
included.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from depthdriver.smoke import coverage
from tests.helpers import REPO

LEGACY_JS = REPO / "depthdriver" / "studio" / "web" / "js" / "smoke_categories.js"
SPA_TS = REPO / "depthdriver" / "studio" / "app" / "src" / "smoke" / "categories.ts"

AT = "2026-12-14T10:00:00"
FP = "fp-current"
OLD_AT = "2026-12-13T09:00:00"
OLD_FP = "fp-old"


def note(**kw):
    base = {"id": "n", "at": AT, "by": "Vira", "text": "", "flagged": False,
            "resolution": None, "run": {"at": AT, "fingerprint": FP}}
    base.update(kw)
    return base


def row(state="pass", notes=(), known=None, review=None, entry_review=None,
        flagged=None, entry_current=True):
    """One payload row, as the studio payload carries it: the notes
    ride on the row, and the coverage layer's verdict and flag are
    computed onto it by the accounting's own functions — the same
    fill coverage.coverage performs (its person_fail / person_flag
    assignments) before the payload is built."""
    r = {"state": state,
         "entry": {"at": AT, "fingerprint": FP, "review": entry_review},
         "entry_current": entry_current,
         "notes": list(notes),
         "flagged": (sum(1 for n in notes
                         if n.get("flagged") and not isinstance(n.get("resolution"), dict))
                     if flagged is None else flagged),
         "review": review, "skip": None, "known": known,
         "proof_failed": state == "fail"}
    r["person_fail"] = coverage.person_fail(r)
    r["person_flag"] = coverage.person_flag(r)
    return r


PARKED = {"run": {"at": AT, "fingerprint": FP},
          "issues": [{"number": 2005, "title": "the tracked fix"}],
          "parked": {"at": AT, "by": "Vira"}, "resurfaced": False}

PERSON_FAIL = note(id="pf", text="Passed, but the pose is wrong.")
VL_FAIL_REVIEW = {"outcome": "fail", "at": AT, "fingerprint": FP}

# The population: the standing cases of the queue's split, plus the
# person-fail cases the surfaces split on. Keys are the case names
# the standings below are asserted under.
POPULATION = {
    # A plain pass: no pools, category passed.
    "plain-pass": row(),
    # A machine failure: proven on its entry, so it rests in
    # Reviewed and never queues for eyes.
    "plain-fail": row(state="fail"),
    # A VL review's No on a passed run: needs a look, queues for eyes.
    "look-vl-review": row(entry_review=VL_FAIL_REVIEW),
    # Her verdict on a passed run, unparked: failed, in Reviewed.
    "person-fail": row(notes=[PERSON_FAIL]),
    # Her verdict, parked under a known issue — the #2005 case: the
    # verdict is the review record, so the case stands in Reviewed
    # and NOT in Known issues, on both surfaces.
    "person-fail-parked": row(notes=[PERSON_FAIL], known=PARKED),
    # A parked look case with no person's word on it: the Known
    # pool's standing member.
    "parked-look": row(entry_review=VL_FAIL_REVIEW, known=PARKED),
    # Her verdict on a run the VL review's flag was already
    # dispositioned on: the verdict outranks the disposition — the
    # case stands in Reviewed, not in Dispositioned, on both
    # surfaces (the second place the SPA's copy dropped the term).
    "person-fail-dispositioned": row(
        notes=[PERSON_FAIL,
               note(id="vlf", by="VL review", text="The result is not what was asked for.",
                    flagged=True,
                    resolution={"at": "2026-12-14T11:00:00", "by": "Marty",
                                "text": "Filed with its fix."})],
        entry_review={"outcome": "fail", "at": AT, "fingerprint": FP},
        flagged=0),
    # Her flag on a look case, parked as well: the flag outranks
    # the park — Flagged pool, not Known, on both surfaces. (The
    # flag rides an older run's snapshot, so it is no verdict.)
    "flagged-parked": row(
        notes=[note(id="fl", text="Needs a look when the fix lands.", flagged=True,
                    run={"at": OLD_AT, "fingerprint": OLD_FP})],
        entry_review=VL_FAIL_REVIEW, known=PARKED),
    # Her verdict and her flag on the same note, parked: Reviewed
    # only — the verdict stands the case down from Known and from
    # Flagged alike.
    "person-fail-flagged-parked": row(
        notes=[note(id="pff", text="Wrong, and I have said so.", flagged=True)],
        known=PARKED),
    # A wordless flag of hers on a passed run: not a verdict — the
    # case needs a look and stands in the Flagged pool.
    "wordless-flag": row(notes=[note(id="wf", text="", flagged=True)]),
    # A resolved verdict lifts: the case is a plain pass again.
    "resolved-note": row(notes=[note(
        id="rn", text="Was wrong.", resolution={"at": AT, "by": "Vira", "text": "Fixed."})]),
    # A machine's worded note on a passed run is no verdict of hers.
    "machine-note": row(notes=[note(id="mn", by="VL review",
                                    text="The reviewing model answered No.")],
                        entry_review={"outcome": "pass", "at": AT, "fingerprint": FP}),
    # A stale case stands in no pool, whatever its records say.
    "stale-parked": row(state="stale", notes=[PERSON_FAIL], known=PARKED,
                        entry_current=False),
    # A case that has not run yet.
    "never-run": row(state="never", entry_current=False),
}

# The standings the population must read, on BOTH surfaces:
# name -> (category, needsEyes, inReviewed, inKnown, inFlagged, inDispositioned)
STANDINGS = {
    "plain-pass": ("passed", False, False, False, False, False),
    "plain-fail": ("failed", False, True, False, False, False),
    "look-vl-review": ("look", True, False, False, False, False),
    "person-fail": ("failed", False, True, False, False, False),
    "person-fail-parked": ("failed", False, True, False, False, False),
    "parked-look": ("look", False, False, True, False, False),
    "person-fail-dispositioned": ("failed", False, True, False, False, False),
    "flagged-parked": ("look", False, False, False, True, False),
    "person-fail-flagged-parked": ("failed", False, True, False, False, False),
    "wordless-flag": ("look", False, False, False, True, False),
    "resolved-note": ("passed", False, False, False, False, False),
    "machine-note": ("passed", False, False, False, False, False),
    "stale-parked": ("stale", False, False, False, False, False),
    "never-run": ("notrun", False, False, False, False, False),
}

DRIVER = """
import * as legacy from {legacy};
import * as spa from {spa};
const rows = {rows};
const names = {names};
function read(m, pf, pflag, r) {{
  return {{
    category: m.categoryOf(r),
    eyes: m.needsEyes(r),
    reviewed: m.inReviewed(r),
    known: m.inKnown(r),
    flaggedPool: m.inFlagged(r),
    dispositioned: m.inDispositioned(r),
    personFail: pf(r) ? pf(r).id : null,
    personFlag: pflag(r) ? pflag(r).id : null,
  }};
}}
const out = {{ legacy: {{}}, spa: {{}}, counts: {{}} }};
for (let i = 0; i < rows.length; i++) {{
  out.legacy[names[i]] = read(legacy, legacy.personFailOf, legacy.personFlagOf, rows[i]);
  out.spa[names[i]] = read(spa, spa.personFailNote, spa.personFlagNote, rows[i]);
}}
out.counts.legacy = legacy.smokeCounts(rows);
out.counts.spa = spa.smokeCounts(rows);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not available to drive the surfaces' bucketing")
class SmokePoolsParity(unittest.TestCase):
    """Both surfaces, one population: identical pools, and the
    standings the queue's rules promise."""

    @classmethod
    def setUpClass(cls):
        names = list(POPULATION)
        script = DRIVER.format(legacy=json.dumps(LEGACY_JS.as_uri()),
                               spa=json.dumps(SPA_TS.as_uri()),
                               rows=json.dumps([POPULATION[n] for n in names]),
                               names=json.dumps(names))
        out = subprocess.run(["node", "--experimental-strip-types",
                              "--input-type=module", "-e", script],
                             capture_output=True, text=True, cwd=REPO)
        assert out.returncode == 0, out.stderr
        cls.got = json.loads(out.stdout)

    def test_surfaces_agree_on_every_row(self):
        for name in POPULATION:
            self.assertEqual(self.got["legacy"][name], self.got["spa"][name],
                             f"the surfaces split on {name}")

    def test_the_standings(self):
        for surface in ("legacy", "spa"):
            for name, want in STANDINGS.items():
                got = self.got[surface][name]
                read = (got["category"], got["eyes"], got["reviewed"],
                        got["known"], got["flaggedPool"], got["dispositioned"])
                self.assertEqual(read, want, f"{surface} misreads {name}")

    def test_person_fail_case_is_reviewed_not_known(self):
        """The #2005 case itself, named: parked and failed on her
        word, the case stands in Reviewed and out of Known issues on
        both surfaces, and the known count excludes it on both."""
        for surface in ("legacy", "spa"):
            got = self.got[surface]["person-fail-parked"]
            self.assertEqual(got["personFail"], "pf")
            self.assertTrue(got["reviewed"])
            self.assertFalse(got["known"])
            self.assertEqual(self.got["counts"][surface]["known"], 1,
                             f"{surface} counts the person-fail case as known")

    def test_counts_reconcile_on_both_surfaces(self):
        for surface in ("legacy", "spa"):
            c = self.got["counts"][surface]
            self.assertEqual(c["eyes"] + c["reviewed"] + c["known"]
                             + c["flagged"] + c["dispositioned"],
                             c["failed"] + c["look"],
                             f"{surface}'s pools do not reconcile")
            self.assertEqual(c["total"], len(POPULATION))

    def test_surfaces_read_the_rows_accounting_not_the_notes(self):
        """The derivation's seat, pinned: a row whose notes would
        judge a verdict but whose carried person_fail is null (the
        accounting judged otherwise) reads as no verdict on both
        surfaces — the surfaces read the row's fields, they do not
        re-derive from the notes."""
        r = row(notes=[PERSON_FAIL])
        r["person_fail"] = None
        r["person_flag"] = None
        script = DRIVER.format(legacy=json.dumps(LEGACY_JS.as_uri()),
                               spa=json.dumps(SPA_TS.as_uri()),
                               rows=json.dumps([r]), names=json.dumps(["pin"]))
        out = subprocess.run(["node", "--experimental-strip-types",
                              "--input-type=module", "-e", script],
                             capture_output=True, text=True, cwd=REPO)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        for surface in ("legacy", "spa"):
            self.assertIsNone(got[surface]["pin"]["personFail"])
            self.assertEqual(got[surface]["pin"]["category"], "passed")


if __name__ == "__main__":
    unittest.main()
