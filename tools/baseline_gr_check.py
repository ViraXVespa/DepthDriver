#!/usr/bin/env python3
"""GameRight's baseline adjudication, in its standalone form.

The pawl (issue #1730) fails a change
whose size baseline re-saves upward without its record — the
record being a growth record under design/baseline-growth.d/.
GameRight's prove machinery carries the same adjudication in
its own form (GameRight #472): an entry that rose since a base
ref fails unless a raise record stands on the entry itself,
chained byte-exact across the move — the record the owning
check's save writes under --allow-raise/--raise-issue. Issue
#1939 recorded adopting that machinery in place of the
pawl, on one bar: the pawl retires only when the adopted
machinery proves verdict-equivalent to it. Issue #2241 ran
that proof, and it does not stand entire:

- on the cases both judges can see, they agree — an
  unrecorded re-save is refused by both, a raise recorded in
  the standing form (the save's record on the entry, the
  worker's growth record beside it — since issue #2935, the
  claims form: the save's claim under
  state/baseline-records/, the worker's growth claim, the
  chaining the landing act's) is passed by both, and on
  the landed tree the two landed reads agree wherever the
  growth ledger stands rendered (GameRight's --ledger-base
  judged the rendered ledger clean against the last carry
  commit across 42 commits of landings, and the pawl's
  --landed read passes the same tree);
- but each judge also passes a change the other refuses: a
  raise recorded only on the entry passes GameRight and
  fails the pawl (no growth record), and a raise recorded
  only as a growth record passes the pawl and fails
  GameRight (no record on the entry). Neither read subsumes
  the other, so neither retires.

This check was the parallel adoption that proof supports:
it ran GameRight's adjudication in the gate beside the
pawl, so a change had to satisfy both records — which is
the form the standing save flow already authors. Since
issue #3167 (the Author's ruling of 2026-12-30: no size
checks outside the weekly sweeps) it runs as a guard
step nowhere — not in tools/check_pr.py's set, not
beside the pawl: it stands as a standalone adjudication
the weekly sweep invokes directly in its own pass, or
a hand charter invokes for a named read. The pawl
stands down the same way; both tools keep their powers
whole for that invocation.

The adjudication runs through `gameright prove file-cap
--baseline-base <base>`: the file-cap check is the one whose
command surfaces the shared function's verdict as a failure.
The docs baseline's half is not adopted here, because it
cannot be: GameRight's docs-size accepts --baseline-base
but does not surface the adjudication — measured on a
planted unrecorded docs re-save, the run reported INFO and
named no problem, while the shared function it documents
(baseline_base_problems) names the move plainly. That gap
is GameRight-side and stands recorded on issue #1939;
until it closes, the docs baseline's GameRight adjudication
is owed, not faked by this wrapper.

GameRight is coupled tooling, never a DepthDriver runtime
dependency (docs/GAMERIGHT.md), so the executable is
located, not imported (tools/gameright_locate.py) — the gate
judges with the live tree and names its version, exactly as
the roadmap gate's wrapper does for the roadmap. When no
nameable install is found the gate says so in plain words
and passes; CI sets BASELINE_GR_REQUIRED=1 on the check
steps, where "cannot run here" is a failure, not a pass
(the roadmap gate's discipline, issue #996).

The database form (issue #3230, GameRight #2976's Step 3
cutover): the record populations crossed to
baselines_depthdriver, GameRight's record acts repointed
in GameRight PR #2980 — a save banks its decision as a
claim row under the branch's context, the landing act
chains claims over rows, and the baseline JSONs and the
growth ledger stand in the tree as the database's renders.
The adjudication below is GameRight's command in its own
current form; what this wrapper restates is the record it
names — no claim file under state/baseline-records/ and
no growth-claim file under design/baseline-growth.d/
stands owed beside a save, and the pawl's tree-side
judgements read the renders, its correspondence
adjudication standing in the weekly consolidation act's
seat-side course.

Run by tools/check_pr.py beside the pawl; by hand:
`python tools/baseline_gr_check.py [--base REF]` — the base
defaults to the merge base with origin/main, as the pawl's.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gameright_locate import coupling_stamp, find_gameright, tooling_version  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
REQUIRED_ENV = "BASELINE_GR_REQUIRED"


def required() -> bool:
    """Whether this run must judge. CI sets BASELINE_GR_REQUIRED on
    the check steps: there, a gate that cannot run has failed, not
    passed — the vacuous green is the one verdict CI may not issue."""
    return os.environ.get(REQUIRED_ENV, "").strip().lower() not in ("", "0", "false", "no")


def merge_base() -> str | None:
    """The merge base with origin/main, the pawl's default base."""
    run = subprocess.run(["git", "merge-base", "origin/main", "HEAD"],
                         cwd=REPO, capture_output=True, text=True)
    if run.returncode != 0:
        return None
    return run.stdout.strip() or None


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Fail when a size baseline re-saves upward without "
                    "GameRight's record: a raise record standing on the "
                    "entry, chained across the move since the base.")
    ap.add_argument("--base", default=None,
                    help="diff base (default: merge-base with origin/main)")
    args = ap.parse_args()

    exe = find_gameright()
    if exe is None:
        if required():
            print("baseline_gr_check: GameRight tooling is not installed on this "
                  f"machine, and {REQUIRED_ENV} is set, so this gate must run "
                  "here — a gate that cannot run has failed, not passed. "
                  "Install the tooling (docs/GAMERIGHT.md).")
            return 1
        print("baseline_gr_check: GameRight tooling is not installed on this "
              "machine, so this gate cannot run here. Install the tooling "
              "(docs/GAMERIGHT.md) to run it locally; CI installs it and "
              "runs this gate there.")
        return 0
    found = tooling_version(exe)
    if found is None:
        if required():
            print(f"baseline_gr_check: found GameRight at {exe}, but its version "
                  f"cannot be named — the gate only judges with tooling whose "
                  f"version it can name, and {REQUIRED_ENV} is set, so a gate "
                  "that cannot run has failed, not passed. Reinstall the "
                  "tooling (docs/GAMERIGHT.md).")
            return 1
        print(f"baseline_gr_check: found GameRight at {exe}, but its version "
              "cannot be named — the gate only judges with tooling whose "
              "version it can name, so it cannot run here. Reinstall the "
              "tooling (docs/GAMERIGHT.md) to run it locally; CI installs "
              "it and runs this gate there.")
        return 0
    stamp = coupling_stamp(exe)
    print(f"baseline_gr_check: judging with GameRight {found} at {exe}"
          + (f" — {stamp}" if stamp else "")
          + " (docs/GAMERIGHT.md).", flush=True)

    base = args.base or merge_base()
    if base is None:
        print("baseline_gr_check: no merge-base with origin/main could be "
              "read, so the change's baseline moves cannot be judged "
              "against it. Fetch origin/main, or pass --base REF.")
        return 1

    run = subprocess.run([exe, "prove", "file-cap", "--root", str(REPO),
                          "--baseline-base", base],
                         capture_output=True, text=True)
    sys.stdout.write(run.stdout or "")
    sys.stderr.write(run.stderr or "")
    if run.returncode:
        print("baseline_gr_check: GameRight's adjudication refuses this "
              "change — an entry rose since the base without a raise "
              "record standing on it. Record the raise in the same change "
              "(re-save through `gameright prove baselines --save "
              "--allow-raise \"<reason>\" --raise-issue #<issue>\" — "
              "the save banks the decision as a claim row under the "
              "branch's context in baselines_depthdriver (issue "
              "#3230), the baseline JSON is not carried by the "
              "change, and the landing act chains the claim over "
              "rows), or bring the file down instead. No growth "
              "record file stands owed beside it: the growth record "
              "is a row banked in the same act.")
        return 1
    print("baseline_gr_check: no upward re-save without its raise "
          "record on the entry (GameRight's adjudication, beside the "
          "pawl's).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
