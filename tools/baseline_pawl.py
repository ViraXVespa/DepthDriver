#!/usr/bin/env python3
"""Fail when a size baseline re-saves upward without its record.

The proves judge a tree against the baseline committed in the
same change, so an upward re-save in the change that grew the
file passed every gate until this pawl (issue #1730). It reads
each size baseline at the merge base and in the change, and:

- an entry that fell or vanished passes bare;
- an entry that ROSE, and any NEW entry, fails unless the same
  change adds a matching growth record for the move: a record
  {"baseline", "path", "from", "to", "reason", "issue"} in a
  per-change file under design/baseline-growth.d/, from/to
  byte-exact against base and change, reason stated, issue named;
- a growth record without its move fails, and one that stood at
  the base, edited or removed, fails — growth records are
  append-only, the history of upward moves and their authority.
  (A record that already stands in the base ledger, carried
  into growth records verbatim, is history, not a new record.)

The ledger (design/baseline-growth.json) is not hand-carried
(issue #2179, GameRight #739's shape): it renders at landing
from the union of landed growth records (tools/baseline_growth.py).
And a change does not carry it (issue #2211): the pawl fails
any change in which the ledger differs from the ledger at
the base — a record carried in it, or a render of the
change's own growth records, alike — instead of adjudicating a
branch's copy. The pawl's judgements of an ordinary change
run on its growth records alone. (The base ledger is still
read: a record the change carries into growth records that
already stands in it is history, not a new record.)

The one ledger a pull request may carry is the render
itself (issue #2256). Until this issue a workflow carried
the render onto main by direct push; branch protection
declines those pushes (GH006), so the render now lands as
its own pull request — the landing desk's render step, the
last step of its landing sequence: a branch off current
main carrying the ledger and, in the pawl's surface,
nothing else. The pawl accepts a ledger difference only in
that shape, and judges it exactly: the baselines and the
growth records stand as they stood at the base, and the
ledger the change carries is the byte-exact render of the
base's growth records — same records, same order, same
bytes the renderer produces. Any other difference falls
back to the standing refusals. And a render over a base
whose ledger already carries a record no growth record
carries is refused with that record named (the landed
read's verdict on the base): the render must never
silently drop a hand-carried record (issue #2187).

The change read has a blind side (issue #2187): it judges a
change against its base, so a record hand-carried into the
ledger on a landing whose own run did not engage the
comparison — or whose base already carried the record —
stood unnamed until a later change tripped over it. The
landed read closes it: with --landed the pawl judges the
tree as it stands, no base — the ledger against the render
of its own growth records, whole — and a record standing in
the ledger that no growth record carries is named, with the
record identified. The render step runs that read before
its render, permitting the not-yet-rendered (the render's
own work), and after its landing, whole; the suite's
standing-tree read holds the tree to the same verdict, so
the next hand-carried record is named in the open instead
of being rendered away silently or found by a later
change's gate.

Judged: design/file-cap-baseline.json and
design/docs-baseline.json (dupe records are not judged). An
unreadable or deleted baseline fails in plain words.

Run by tools/check_pr.py; by hand:
`python tools/baseline_pawl.py [--base REF]`, or the landed
read: `python tools/baseline_pawl.py --landed
[--allow-unrendered]`.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINES = ("design/file-cap-baseline.json", "design/docs-baseline.json")
LEDGER = "design/baseline-growth.json"
GROWTH_RECORD_DIR = "design/baseline-growth.d"
ISSUE = re.compile(r"^#\d+$")


def parse_baseline(text: str | None, rel: str) -> tuple[dict[str, int] | None, str]:
    """({path: bytes} | None, problem): None means the file does
    not stand. Dupe records are skipped; anything else
    unreadable is a problem."""
    if text is None:
        return None, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"{rel} cannot be read as JSON: {exc}"
    if not isinstance(data, list):
        return None, f"{rel} must be a JSON list of records"
    entries: dict[str, int] = {}
    for index, entry in enumerate(data):
        if isinstance(entry, dict) and "dupe" in entry:
            continue
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("path"), str)
            or not entry.get("path")
            or not isinstance(entry.get("bytes"), int)
            or isinstance(entry.get("bytes"), bool)
        ):
            return None, f"{rel} entry {index + 1} is not a " '{"path", "bytes"} record'
        entries[entry["path"]] = entry["bytes"]
    return entries, ""


def parse_records(text: str | None, rel: str) -> tuple[list[dict] | None, str]:
    """([records] | None, problem): a growth record list — the
    ledger, or one growth record file. None: it does not stand."""
    if text is None:
        return None, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"{rel} cannot be read as JSON: {exc}"
    if not isinstance(data, list) or any(not isinstance(r, dict) for r in data):
        return None, f"{rel} must be a JSON list of record objects"
    return data, ""

parse_ledger = parse_records  # the ledger's name for it


def _canon(record: dict) -> str:
    return json.dumps(record, sort_keys=True)


def _union(groups: list[list[dict]]) -> list[dict]:
    """Groups unioned in order, a record standing on more than
    one standing once — the renderer's rule, restated."""
    seen: set[str] = set()
    records: list[dict] = []
    for group in groups:
        for record in group:
            if _canon(record) not in seen:
                seen.add(_canon(record))
                records.append(record)
    return records


def _render_text(records: list[dict]) -> str:
    """The ledger's canonical text for a record list — the
    renderer's rule (tools/baseline_growth.py's render_text),
    restated; the two are kept in agreement by the tests."""
    if not records:
        return "[]\n"
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    return "[\n" + ",\n".join(lines) + "\n]\n"


def _describe(record: dict) -> str:
    return (f"{record.get('baseline')}: {record.get('path')} "
            f"{record.get('from')} -> {record.get('to')}")


def _record_problem(record: dict) -> str:
    """Why a growth record cannot stand, or "" if it can."""
    if record.get("baseline") not in BASELINES:
        return f"its baseline is not one of {', '.join(BASELINES)}"
    if not isinstance(record.get("path"), str) or not record.get("path"):
        return "it names no path"
    frm, to = record.get("from"), record.get("to")
    if not (frm is None or (isinstance(frm, int) and not isinstance(frm, bool))):
        return "its from is neither a byte count nor null (a new entry)"
    if not isinstance(to, int) or isinstance(to, bool):
        return "its to is not a byte count"
    if not isinstance(record.get("reason"), str) or not record["reason"].strip():
        return "it states no reason"
    if not isinstance(record.get("issue"), str) or not ISSUE.match(record["issue"]):
        return "it names no authorising issue (in the form #1234)"
    return ""


def check(base: dict[str, dict[str, int] | None],
          head: dict[str, dict[str, int] | None],
          base_groups: list[list[dict]], head_groups: list[list[dict]],
          base_ledger: list[dict], head_ledger: list[dict],
          *, base_ledger_text: str | None = None,
          head_ledger_text: str | None = None) -> list[str]:
    """The pawl's verdict, as problem lines (empty is a pass).
    base/head map each baseline to its entries (None: the file
    does not stand); the group args are each side's growth record
    files' record lists, in name order. A record added by the
    change that already stands in the base ledger is history
    carried into growth records (the #2179 migration's shape),
    not a new record: it needs no move. The ledger texts are
    the two sides' ledger files as written (None: that side's
    file does not stand, or the caller reads records only);
    the render shape (issue #2256) is judged on them, byte
    for byte — without them, any ledger difference is the
    standing refusal."""
    problems: list[str] = []
    moves: dict[tuple[str, str], tuple[int | None, int]] = {}
    for rel in BASELINES:
        before, after = base.get(rel), head.get(rel)
        if before is not None and after is None:
            problems.append(
                f"{rel} stood at the base and is gone in this change — "
                "deleting a baseline disarms its cap; re-save instead")
            continue
        for path, to in (after or {}).items():
            frm = (before or {}).get(path)
            if frm is None or to > frm:
                moves[(rel, path)] = (frm, to)
    base_records = _union(base_groups)
    head_records = _union(head_groups)
    by_canon = {}
    for record in base_records + head_records:
        by_canon.setdefault(_canon(record), record)
    base_count = Counter(_canon(r) for r in base_records)
    head_count = Counter(_canon(r) for r in head_records)
    # Growth records are append-only: every record that stood at
    # the base must still stand, unchanged.
    for canon in (base_count - head_count).elements():
        problems.append(
            f"{GROWTH_RECORD_DIR}: the record ({_describe(by_canon[canon])}) stood "
            "at the base and was edited or removed — growth records are "
            "append-only; land a correction as a new record")
    base_ledger_canons = {_canon(r) for r in base_ledger}
    for canon in (head_count - base_count).elements():
        record = by_canon[canon]
        if canon in base_ledger_canons:
            continue  # history carried into growth records, verbatim
        why = _record_problem(record)
        if why:
            problems.append(
                f"{GROWTH_RECORD_DIR}: a record added by this change cannot stand: {why}")
            continue
        key = (record["baseline"], record["path"])
        if moves.get(key) == (record["from"], record["to"]):
            del moves[key]
        else:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the record ({_describe(record)}) names no "
                "upward move in this change — records land with their "
                "move, never ahead of it")
    for (rel, path), (frm, to) in sorted(moves.items()):
        if frm is None:
            problems.append(
                f"{rel}: {path} is a new baseline entry at {to} bytes "
                f"with no record in {GROWTH_RECORD_DIR}/ — a new entry is an upward "
                "move; record it (path, from, to, reason, issue) as a "
                "growth record in the same change")
        else:
            problems.append(
                f"{rel}: {path} rose {frm} -> {to} bytes with no record "
                f"in {GROWTH_RECORD_DIR}/ — record the move (path, from, to, "
                "reason, issue) as a growth record in the same change, or "
                "bring the file down instead")
    # The ledger is not carried by a change (issue #2211): it
    # renders on main, from the landed growth records — so in a
    # change it must stand exactly as it stood at the base. A
    # ledger that differs is named, never adjudicated: the
    # change's records stand as growth records, and the
    # judgements above ran on those alone. The one exception
    # is the render itself (issue #2256), judged exactly here:
    # within the pawl's surface nothing else moved — the
    # baselines and the growth records stand as they stood at
    # the base — and the ledger carried is the byte-exact
    # render of the base's growth records.
    if head_ledger_text is not None or base_ledger_text is not None:
        differs = head_ledger_text != base_ledger_text
    else:
        differs = head_ledger != base_ledger
    if differs:
        surface_still = head == base and head_records == base_records
        if surface_still and head_ledger_text is not None:
            # A ledger-only change in the pawl's surface reads
            # as the landing render; judge it as exactly that.
            # First the base itself: a record the base ledger
            # carries that no base growth record carries is
            # hand-carried, and a render over it would drop it
            # silently — the landed read's verdict on the base
            # refuses the render with the record named (#2187).
            carried = check_landed(base_groups, base_ledger,
                                   allow_unrendered=True)
            if carried:
                for problem in carried:
                    problems.append(f"at the base: {problem}")
            elif head_ledger_text != _render_text(base_records):
                problems.append(
                    f"{LEDGER}: this change moves nothing in the "
                    "pawl's surface but the ledger, so it reads as "
                    "the landing render (issue #2256) — but the "
                    "ledger it carries is not the exact render of "
                    f"the growth records standing at the base in "
                    f"{GROWTH_RECORD_DIR}/: the render is mechanical (same "
                    "records, same order, same bytes). Re-render "
                    "over the base's growth records "
                    "(`python tools/baseline_growth.py --write` on "
                    "a tree whose growth records are the base's) "
                    "and carry nothing else in the surface")
        else:
            problems.append(
                f"{LEDGER}: the ledger in this change differs from the "
                "ledger at the base — a change does not carry the "
                "ledger: it renders on main from the landed "
                "growth records, so neither a record carried in it nor "
                "a render of the change's own growth records is "
                f"adjudicated here. Carry the records as growth records "
                f"in {GROWTH_RECORD_DIR}/ and leave the ledger as it stood "
                "at the base. The one ledger a pull request may "
                "carry is the render itself (issue #2256): the "
                "baselines and the growth records standing as they "
                "stood at the base, and the ledger standing as the "
                "exact render of those growth records — the landing "
                "desk's render step")
    return problems


def check_landed(head_groups: list[list[dict]], head_ledger: list[dict],
                 *, allow_unrendered: bool = False) -> list[str]:
    """The landed read (issue #2187): the tree as it stands,
    no base — the ledger against the render of the tree's own
    growth records, whole. A record standing in the ledger
    that no growth record carries is hand-carried, and is
    named with the record identified; a record the
    growth records carry that the ledger lacks is unrendered
    — the render step's own work, permitted only under
    allow_unrendered (the render step's pre-render read,
    where the render that follows cures it and the
    post-landing read judges whole); a ledger holding the
    render's records in another order is named as such.
    Empty is a pass."""
    problems: list[str] = []
    rendered = _union(head_groups)
    rendered_count = Counter(_canon(r) for r in rendered)
    ledger_count = Counter(_canon(r) for r in head_ledger)
    by_canon: dict[str, dict] = {}
    for record in rendered + head_ledger:
        by_canon.setdefault(_canon(record), record)
    for canon in (ledger_count - rendered_count).elements():
        record = by_canon[canon]
        problem = (
            f"{LEDGER}: the record ({_describe(record)}) stands in the "
            f"ledger with no growth record carrying it in {GROWTH_RECORD_DIR}/ — "
            "it was hand-carried; a record lands as a growth record in "
            "the change that makes its move, and the ledger renders "
            "from the growth records at landing")
        why = _record_problem(record)
        if why:
            problem += f"; it also cannot stand as a record: {why}"
        problems.append(problem)
    if not allow_unrendered:
        for canon in (rendered_count - ledger_count).elements():
            problems.append(
                f"{LEDGER}: the record ({_describe(by_canon[canon])}) "
                f"stands in {GROWTH_RECORD_DIR}/ but not in the ledger — the "
                "ledger renders at landing from the union of landed "
                "growth records; let the landing desk's render step "
                "land it (a change does not carry the render, "
                "issues #2211/#2256)")
    if ledger_count == rendered_count and head_ledger != rendered:
        problems.append(
            f"{LEDGER}: the ledger holds the growth records' records "
            "in an order the render does not produce — the ledger "
            "renders at landing in the growth records' union order, "
            "mechanically; do not order it by hand")
    return problems


def _show(base: str, rel: str) -> str | None:
    r = subprocess.run(["git", "show", f"{base}:{rel}"],
                       cwd=REPO, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def _head_text(rel: str) -> str | None:
    path = REPO / rel
    return path.read_text(encoding="utf-8-sig") if path.is_file() else None


def _show_exact(base: str, rel: str) -> str | None:
    """A file's text at a ref, decoded as UTF-8 exactly — the
    render read compares the ledger byte for byte, which a
    locale decoding cannot promise. None: the file does not
    stand at the ref, or is not UTF-8."""
    r = subprocess.run(["git", "show", f"{base}:{rel}"],
                       cwd=REPO, capture_output=True)
    if r.returncode != 0:
        return None
    try:
        return r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _head_exact(rel: str) -> str | None:
    """The standing file's text, decoded as UTF-8 exactly.
    None: it does not stand, or is not UTF-8."""
    path = REPO / rel
    if not path.is_file():
        return None
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _base_groups(base: str) -> tuple[list[list[dict]], list[str]]:
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", base, "--", GROWTH_RECORD_DIR],
                       cwd=REPO, capture_output=True, text=True)
    groups: list[list[dict]] = []
    problems: list[str] = []
    for rel in sorted(r.stdout.splitlines()):
        if rel.endswith(".json"):
            records, problem = parse_records(_show(base, rel), rel)
            if problem:
                problems.append(f"at the base: {problem}")
            else:
                groups.append(records or [])
    return groups, problems


def _head_groups() -> tuple[list[list[dict]], list[str]]:
    groups: list[list[dict]] = []
    problems: list[str] = []
    record_dir = REPO / GROWTH_RECORD_DIR
    if record_dir.is_dir():
        for path in sorted(record_dir.glob("*.json")):
            records, problem = parse_records(
                path.read_text(encoding="utf-8-sig"), f"{GROWTH_RECORD_DIR}/{path.name}")
            if problem:
                problems.append(problem)
            else:
                groups.append(records or [])
    return groups, problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None,
                    help="diff base (default: merge-base with origin/main)")
    ap.add_argument("--landed", action="store_true",
                    help="judge the tree as it stands, no base: the "
                         "ledger against the render of its own "
                         "growth records, whole (issue #2187)")
    ap.add_argument("--allow-unrendered", action="store_true",
                    help="with --landed: permit growth records "
                         "the ledger does not yet carry — the render "
                         "step's pre-render read; hand-carried "
                         "records still fail")
    args = ap.parse_args(argv)
    if args.allow_unrendered and not args.landed:
        print("baseline_pawl: --allow-unrendered reads only with "
              "--landed", file=sys.stderr)
        return 2
    if args.landed:
        problems: list[str] = []
        head_groups, found = _head_groups()
        problems.extend(found)
        head_ledger, problem = parse_records(_head_text(LEDGER), LEDGER)
        if problem:
            problems.append(problem)
        problems.extend(check_landed(head_groups, head_ledger or [],
                                     allow_unrendered=args.allow_unrendered))
        if problems:
            for problem in problems:
                print(f"baseline_pawl: {problem}")
            return 1
        if args.allow_unrendered:
            print("baseline_pawl: no hand-carried record stands in "
                  "the landed ledger")
        else:
            print("baseline_pawl: the landed ledger is the render "
                  "of its growth records, whole")
        return 0
    base = args.base
    if base is None:
        r = subprocess.run(["git", "merge-base", "origin/main", "HEAD"],
                           cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            print("baseline_pawl: no merge-base with origin/main "
                  "(fetch it, or pass --base REF)", file=sys.stderr)
            return 2
        base = r.stdout.strip()
    problems: list[str] = []
    base_maps: dict[str, dict[str, int] | None] = {}
    head_maps: dict[str, dict[str, int] | None] = {}
    for rel in BASELINES:
        base_maps[rel], problem = parse_baseline(_show(base, rel), rel)
        if problem:
            problems.append(f"at the base: {problem}")
        head_maps[rel], problem = parse_baseline(_head_text(rel), rel)
        if problem:
            problems.append(problem)
    base_groups, found = _base_groups(base)
    problems.extend(found)
    head_groups, found = _head_groups()
    problems.extend(found)
    base_ledger, problem = parse_records(_show(base, LEDGER), LEDGER)
    if problem:
        problems.append(f"at the base: {problem}")
    head_ledger, problem = parse_records(_head_text(LEDGER), LEDGER)
    if problem:
        problems.append(problem)
    base_ledger_text = _show_exact(base, LEDGER)
    head_ledger_text = _head_exact(LEDGER)
    problems.extend(check(base_maps, head_maps, base_groups, head_groups,
                          base_ledger or [], head_ledger or [],
                          base_ledger_text=base_ledger_text,
                          head_ledger_text=head_ledger_text))
    if problems:
        for problem in problems:
            print(f"baseline_pawl: {problem}")
        return 1
    if (head_ledger_text is not None
            and head_ledger_text != base_ledger_text
            and head_ledger_text == _render_text(_union(base_groups))):
        print("baseline_pawl: the change is the landing render of "
              "the base's growth records, exact (issue #2256)")
    else:
        print("baseline_pawl: no upward re-save without its record")
    return 0


if __name__ == "__main__":
    sys.exit(main())
