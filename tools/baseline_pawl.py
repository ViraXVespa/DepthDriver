#!/usr/bin/env python3
"""Fail when a size baseline re-saves upward without its record.

The file-cap and docs-size proves judge a tree against the
baseline committed in the same change (standing is exactly the
recorded size), so a change that grew a baselined file and
re-saved the baseline upward in the same landing passed every
gate — 33 of the 58 landings that touched the file-cap baseline
after the cap was set raised an entry (issue #1730), while the
design text went on saying the baseline only ever moves down.

This guard is the pawl. It reads each size baseline at the
change's merge base and in the change, and:

- an entry that fell or vanished passes bare — the ratchet
  paying debt down, as designed;
- an entry that ROSE, and any NEW entry, fails unless the same
  change adds a matching record to the growth ledger
  (design/baseline-growth.json): {"baseline", "path", "from",
  "to", "reason", "issue"}, from/to byte-exact against the base
  and the change, the reason stated, the issue named;
- a ledger record added without its move fails (records land
  with their move, never ahead of it), and a record that stood
  at the base, edited or removed, fails — the ledger is
  append-only, the history of upward moves and their authority.

The separate baseline-only-PR shape was rejected on the issue:
the prove's exact-match verdict (an entry above its file is
STALE, a file above its entry is GREW) leaves that sequence no
green ordering. Growth stays landable in one change — but
never silently, and never by rote.

Judged: the size entries of design/file-cap-baseline.json and
design/docs-baseline.json (dupe records are not judged; none
stand today). An unreadable or deleted baseline is a failure
in plain words — never a silent pass.

Run by tools/check_pr.py; by hand:
`python tools/baseline_pawl.py [--base REF]`.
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
ISSUE = re.compile(r"^#\d+$")


def parse_baseline(text: str | None, rel: str) -> tuple[dict[str, int] | None, str]:
    """({path: bytes} | None, problem): None means the file does
    not stand. Dupe records are skipped (not this guard's
    subject); anything else unreadable is a problem."""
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


def parse_ledger(text: str | None) -> tuple[list[dict] | None, str]:
    """([records] | None, problem): None means the ledger does
    not stand — no records yet, a state, not a failure."""
    if text is None:
        return None, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"{LEDGER} cannot be read as JSON: {exc}"
    if not isinstance(data, list) or any(not isinstance(r, dict) for r in data):
        return None, f"{LEDGER} must be a JSON list of record objects"
    return data, ""


def _canon(record: dict) -> str:
    return json.dumps(record, sort_keys=True)


def _describe(record: dict) -> str:
    return (f"{record.get('baseline')}: {record.get('path')} "
            f"{record.get('from')} -> {record.get('to')}")


def _record_problem(record: dict) -> str:
    """Why an added ledger record cannot stand, or "" if it can."""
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
          base_records: list[dict], head_records: list[dict]) -> list[str]:
    """The pawl's verdict on one change, as problem lines (empty
    is a pass). base/head map each baseline to its entries
    (None: the file does not stand on that side)."""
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
    by_canon = {}
    for record in base_records + head_records:
        by_canon.setdefault(_canon(record), record)
    base_count = Counter(_canon(r) for r in base_records)
    head_count = Counter(_canon(r) for r in head_records)
    # The ledger's history is append-only: every record that stood
    # at the base must still stand, unchanged.
    for canon in (base_count - head_count).elements():
        problems.append(
            f"{LEDGER}: the record ({_describe(by_canon[canon])}) stood "
            "at the base and was edited or removed — the ledger is "
            "append-only; land a correction as a new record")
    for canon in (head_count - base_count).elements():
        record = by_canon[canon]
        why = _record_problem(record)
        if why:
            problems.append(
                f"{LEDGER}: a record added by this change cannot stand: {why}")
            continue
        key = (record["baseline"], record["path"])
        if moves.get(key) == (record["from"], record["to"]):
            del moves[key]
        else:
            problems.append(
                f"{LEDGER}: the record ({_describe(record)}) names no "
                "upward move in this change — records land with their "
                "move, never ahead of it")
    for (rel, path), (frm, to) in sorted(moves.items()):
        if frm is None:
            problems.append(
                f"{rel}: {path} is a new baseline entry at {to} bytes "
                f"with no record in {LEDGER} — a new entry is an upward "
                "move; record it (path, from, to, reason, issue) in "
                "the same change")
        else:
            problems.append(
                f"{rel}: {path} rose {frm} -> {to} bytes with no record "
                f"in {LEDGER} — record the move (path, from, to, "
                "reason, issue) in the same change, or bring the "
                "file down instead")
    return problems


def _show(base: str, rel: str) -> str | None:
    r = subprocess.run(["git", "show", f"{base}:{rel}"],
                       cwd=REPO, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def _head_text(rel: str) -> str | None:
    path = REPO / rel
    return path.read_text(encoding="utf-8-sig") if path.is_file() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=None,
                    help="diff base (default: merge-base with origin/main)")
    args = ap.parse_args(argv)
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
    base_records, problem = parse_ledger(_show(base, LEDGER))
    if problem:
        problems.append(f"at the base: {problem}")
    head_records, problem = parse_ledger(_head_text(LEDGER))
    if problem:
        problems.append(problem)
    problems.extend(check(base_maps, head_maps,
                          base_records or [], head_records or []))
    if problems:
        for problem in problems:
            print(f"baseline_pawl: {problem}")
        return 1
    print("baseline_pawl: no upward re-save without its record")
    return 0


if __name__ == "__main__":
    sys.exit(main())
