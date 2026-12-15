#!/usr/bin/env python3
"""Fail when the growth ledger is carried by hand.

The growth ledger (design/baseline-growth.json) is the
append-only history of every upward size-baseline move and
its authority. Until issue #2179 its records were appended
by hand in the change that raised the baseline, and this
guard demanded exactly that — so every landing paid a
textual-union adjudication whenever main moved under its
branch (PR #2171 reconciled the file three times in one
flight).

The records now render at landing, in GameRight #760's
mechanism: a record's derived half {baseline, path, from,
to} is a byte-exact function of the move, and its authored
half {reason, issue} is the raise record the check's own
save writes onto the baseline entry under --allow-raise /
--raise-issue. A branch carries only that raise, on the
entry; at landing, `gameright prove baselines
--assemble-ledger` assembles the ledger's records from
the verified moves and the entries' raise chains, and
`--ledger-base` judges the landed tree.

This guard is the pawl of the new shape. Reading each
size baseline and the ledger at the change's merge base
and in the change, it fails when a record that stood at
the base was edited or removed (the ledger is
append-only; its standing bytes are history), and when a
ledger record added by the change is not the landing
assembly's own product: malformed, naming no upward move
in this change, or not byte-equal to the record the
assembly derives from the raise standing on the entry
for that segment of the move. A hand-authored record —
one whose reason or issue is not the raise's own —
carries a second denomination of the move, and fails.

An entry that fell or vanished passes bare (the ratchet
paying debt down); a baseline file deleted outright
fails — deleting a baseline disarms its cap. What this
guard no longer does is demand a ledger record in the
change that raises a baseline: that demand was the
hand-carry tax. A rose entry's coverage by its raises is
the proves' own base check's verdict (the file-cap and
docs-size checks judge the standing baseline against its
version at the base, raise chains included).

Judged: the size entries of design/file-cap-baseline.json
and design/docs-baseline.json (dupe records are not
judged; none stand today). An unreadable baseline is a
failure in plain words — never a silent pass.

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


def parse_baseline(text: str | None, rel: str) -> tuple[dict[str, dict] | None, str]:
    """({path: {"bytes", "raises"}} | None, problem): None
    means the file does not stand. Dupe records are skipped
    (not this guard's subject); anything else unreadable is
    a problem. The "raises" list is carried in the map: the
    ledger's records are derived from it at landing."""
    if text is None:
        return None, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"{rel} cannot be read as JSON: {exc}"
    if not isinstance(data, list):
        return None, f"{rel} must be a JSON list of records"
    entries: dict[str, dict] = {}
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
        raises = entry.get("raises", [])
        if not isinstance(raises, list) or any(
            not isinstance(r, dict) for r in raises
        ):
            return None, (f"{rel} entry {index + 1} ({entry['path']}) "
                          'carries a "raises" that is not a list of records')
        entries[entry["path"]] = {"bytes": entry["bytes"], "raises": raises}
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


def _assembled_records(rel: str, path: str, entry: dict,
                       frm: int | None, to: int) -> list[dict]:
    """The ledger records the landing assembly derives for
    one entry's upward move: the raises standing on the
    entry that chain byte-exact across the move, in standing
    order, rendered as ledger records. Raises that do not
    chain across the move assemble nothing here (the
    assembly refuses them at landing, in the tool's words)."""
    chain: list[dict] = []
    current = frm
    for record in entry.get("raises", []):
        if current == to:
            break
        if (
            record.get("from") == current
            and isinstance(record.get("to"), int)
            and not isinstance(record.get("to"), bool)
        ):
            chain.append(record)
            current = record["to"]
    if current != to:
        return []
    return [
        {"baseline": rel, "path": path, "from": r.get("from"),
         "to": r.get("to"), "reason": r.get("reason"),
         "issue": r.get("issue")}
        for r in chain
    ]


def check(base: dict[str, dict[str, dict] | None],
          head: dict[str, dict[str, dict] | None],
          base_records: list[dict], head_records: list[dict]) -> list[str]:
    """The pawl's verdict on one change, as problem lines
    (empty is a pass). base/head map each baseline to its
    entry records (None: the file does not stand there)."""
    problems: list[str] = []
    moves: dict[tuple[str, str], tuple[int | None, int]] = {}
    for rel in BASELINES:
        before, after = base.get(rel), head.get(rel)
        if before is not None and after is None:
            problems.append(
                f"{rel} stood at the base and is gone in this change — "
                "deleting a baseline disarms its cap; re-save instead")
            continue
        for path, entry in (after or {}).items():
            frm_entry = (before or {}).get(path)
            frm = frm_entry["bytes"] if frm_entry else None
            if frm is None or entry["bytes"] > frm:
                moves[(rel, path)] = (frm, entry["bytes"])
    by_canon = {}
    for record in base_records + head_records:
        by_canon.setdefault(_canon(record), record)
    base_count = Counter(_canon(r) for r in base_records)
    head_count = Counter(_canon(r) for r in head_records)
    for canon in (base_count - head_count).elements():
        problems.append(
            f"{LEDGER}: the record ({_describe(by_canon[canon])}) stood "
            "at the base and was edited or removed — the ledger is "
            "append-only; land a correction as a new record")
    assembled: dict[str, dict] = {}
    for (rel, path), (frm, to) in moves.items():
        entry = (head.get(rel) or {}).get(path) or {}
        for record in _assembled_records(rel, path, entry, frm, to):
            assembled[_canon(record)] = record
    for canon in (head_count - base_count).elements():
        record = by_canon[canon]
        why = _record_problem(record)
        if why:
            problems.append(
                f"{LEDGER}: a record added by this change cannot stand: {why}")
            continue
        key = (record["baseline"], record["path"])
        if key not in moves:
            problems.append(
                f"{LEDGER}: the record ({_describe(record)}) names no "
                "upward move in this change — records land with their "
                "move, never ahead of it")
        elif canon not in assembled:
            problems.append(
                f"{LEDGER}: the record ({_describe(record)}) is not "
                "the record the landing assembly derives from the "
                "raise standing on the entry — records are assembled "
                "at landing from the entry's raises (re-save with "
                "--allow-raise \"<reason>\" --raise-issue #<issue>); "
                "a record authored beside the raise is a second "
                "denomination of the move")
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
    base_maps, head_maps = {}, {}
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
    print("baseline_pawl: the growth ledger stands append-only, "
          "its new records the raises' own")
    return 0


if __name__ == "__main__":
    sys.exit(main())
