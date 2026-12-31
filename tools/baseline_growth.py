#!/usr/bin/env python3
"""Render the baseline growth ledger from its growth records.

Until issue #2179 the ledger (design/baseline-growth.json) was
hand-carried by every landing that raised a size baseline: each
PR appended its records to the one shared file, and every time
main moved under a branch a worker adjudicated the file's
conflict by textual union — PR #2171 reconciled it three times
in one flight; #2172/#2174/#2175 unioned it again. The records
are mechanical (the measuring check records the raise it
made: {baseline, path, from, to, reason, issue}), so the file
is derived content, and derived content renders at landing —
the shape GameRight #739 landed for its benchmark summaries
(GameRight PR #801), carried here.

The growth records are the source: design/baseline-growth.d/
holds one JSON file per change, each a list of that change's
records, in an unshared file no other change touches. This
tool renders the ledger as the union of the growth records —
files in name order, records in file order, a record standing
on more than one file standing once — in one canonical form,
so two renders of the same growth records agree byte for byte
and a second render changes nothing.

The render rides the landing (issue #3015): at the work PR's
landing head — the head containing the current main tip — the
landing act runs this render as its last step, and the rendered
ledger rides the work PR as a landing commit; no render PR
follows a landing. (The render's earlier routes stand in the
record: a workflow's direct-push carry until branch protection
declined it, GH006, then its own pull request as the landing
sequence's last step, issue #2256.) The baseline pawl
(tools/baseline_pawl.py) verifies a change's growth records,
and accepts a ledger difference only as that render —
the baselines and growth records standing as they stood at
the base, the ledger standing as this tool's render of
them — instead of adjudicating a hand-carried copy.

By hand: `python tools/baseline_growth.py` verifies the
committed ledger matches its growth records;
`python tools/baseline_growth.py --write` re-renders it.

Appending a record was this tool's other half (issue #2034):
`--append` wrote the record with its "from" chained from the
branch's base, verified byte-exact at write time — and a
merge-up moved the base under it, so the chain the record
carried was the chain of a base that no longer stood (issue
#2935's specimen: the hand cure, record by record). The
claims form retires it: a branch authors the record as a
claim — {baseline, path, to, reason, issue}, no "from", the
decision without its chaining — and the landing assembly
(`--assemble --base REF`) assigns each standing claim its
"from" from the entry's value in the base's baselines (the
materialized folds the landing chains against), staging
claims on one entry in ascending-"to" order so each chains
from the last, and refusing a claim that names no upward
move from where its chain stands. The assembly completes
the claim's own file in the landing act; nothing else is
written. It does not write the ledger (issue #2211): the
ledger renders on main at landing — the union the checks
judge is computed from the growth records, never read from
a branch's copy of the ledger.

The database form (issue #3230, GameRight #2976's Step 3
cutover): the growth records crossed to
baselines_depthdriver and the ledger stands in the tree as
the database's render. Where the growth record population
does not stand, this tool's render and assembly — acts
over the file population — name the database form in plain
words and write nothing: the ledger renders from the
database through GameRight's baselines-render, and a claim
banks as a row through the record acts, its chaining the
landing act over rows. Where the population stands, the
tool works as it always worked.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GROWTH_RECORD_DIR = "design/baseline-growth.d"
LEDGER = "design/baseline-growth.json"
BASELINES = ("design/file-cap-baseline.json", "design/docs-baseline.json")
ISSUE = re.compile(r"^#\d+$")
FORM = ('{"baseline": one of ' + ", ".join(BASELINES) + ', '
        '"path": the baselined file\'s repo-relative path, '
        '"from": its byte count at the base, or null for a new entry, '
        '"to": its byte count now, "reason": why the entry rose, '
        '"issue": "#<number>"}')


class Refusal(Exception):
    """The assembly is refused, in plain words; nothing is written."""


def parse_growth_records(text: str | None, rel: str) -> tuple[list[dict] | None, str]:
    """([records] | None, problem): one growth record file's
    records. None means the file does not stand."""
    if text is None:
        return None, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"{rel} cannot be read as JSON: {exc}"
    if not isinstance(data, list) or any(not isinstance(r, dict) for r in data):
        return None, f"{rel} must be a JSON list of record objects"
    return data, ""


def union_records(groups: list[list[dict]]) -> list[dict]:
    """The union of growth record groups, in order: a record
    that stands on more than one group stands once, at its
    first standing."""
    seen: set[str] = set()
    records: list[dict] = []
    for group in groups:
        for record in group:
            canon = json.dumps(record, sort_keys=True)
            if canon not in seen:
                seen.add(canon)
                records.append(record)
    return records


def render_text(records: list[dict]) -> str:
    """The ledger's one canonical form: one record per line.
    A record stands whole on its line, so anything a record
    carries on its own line — the release check's allowance
    marker on the smoke media record is the standing instance —
    stays on the line it governs."""
    if not records:
        return "[]\n"
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    return "[\n" + ",\n".join(lines) + "\n]\n"


def collect(root: Path) -> tuple[list[dict], list[str]]:
    """(records, problems): the union of the growth record
    files standing under root, in name order."""
    record_dir = root / GROWTH_RECORD_DIR
    groups: list[list[dict]] = []
    problems: list[str] = []
    if record_dir.is_dir():
        for path in sorted(record_dir.glob("*.json")):
            records, problem = parse_growth_records(
                path.read_text(encoding="utf-8-sig"), f"{GROWTH_RECORD_DIR}/{path.name}")
            if problem:
                problems.append(problem)
            else:
                groups.append(records or [])
    return union_records(groups), problems


def record_problem(record: dict) -> str:
    """Why a record cannot stand, or "" if it can — the form
    the baseline pawl judges (kept in agreement by the tests)."""
    if record.get("baseline") not in BASELINES:
        return f"its baseline is not one of {', '.join(BASELINES)}"
    if not isinstance(record.get("path"), str) or not record.get("path"):
        return "it names no path"
    frm, to = record.get("from"), record.get("to")
    if not (frm is None or (isinstance(frm, int) and not isinstance(frm, bool))):
        return "its from is neither a byte count nor null (a new entry)"
    if not isinstance(to, int) or isinstance(to, bool):
        return "its to is not a byte count"
    if frm is not None and to <= frm:
        return f"its move is not upward ({frm} -> {to}); only upward moves are recorded"
    if not isinstance(record.get("reason"), str) or not record["reason"].strip():
        return "it states no reason"
    if not isinstance(record.get("issue"), str) or not ISSUE.match(record["issue"]):
        return "it names no authorising issue (in the form #1234)"
    return ""


def parse_entries(text: str | None, rel: str) -> dict[str, int]:
    """{path: bytes} for one baseline text (dupe records are
    not size entries); a missing file reads as no entries."""
    if text is None:
        return {}
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Refusal(f"{rel} cannot be read as JSON: {exc}") from exc
    if not isinstance(data, list):
        raise Refusal(f"{rel} must be a JSON list of records")
    entries: dict[str, int] = {}
    for entry in data:
        if isinstance(entry, dict) and "dupe" in entry:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("bytes"), int):
            entries[entry["path"]] = entry["bytes"]
    return entries


def claim_problem(record: dict) -> str:
    """Why a claim — a growth record carrying no "from", the
    branch form (issue #2935) — cannot stand, or "" if it can:
    the decision complete (baseline, path, to, reason, issue),
    the chaining the landing assembly's. The form the
    baseline pawl judges (kept in agreement by the tests)."""
    if "from" in record:
        return "it carries its from — the hand-chained form; a branch " \
               "writes the claim and the landing assembly chains it"
    if record.get("baseline") not in BASELINES:
        return f"its baseline is not one of {', '.join(BASELINES)}"
    if not isinstance(record.get("path"), str) or not record.get("path"):
        return "it names no path"
    if not isinstance(record.get("to"), int) or isinstance(record.get("to"), bool):
        return "its to is not a byte count"
    if not isinstance(record.get("reason"), str) or not record["reason"].strip():
        return "it states no reason"
    if not isinstance(record.get("issue"), str) or not ISSUE.match(record["issue"]):
        return "it names no authorising issue (in the form #1234)"
    return ""


def _git_show(root: Path, ref: str, rel: str) -> str | None:
    r = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=root,
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def _collect_groups(root: Path) -> tuple[list[tuple[str, list[dict]]], list[str]]:
    """([(file name, records)], problems): the growth record
    files standing under root, in name order, un-unioned —
    the assembly completes a claim in its own file."""
    record_dir = root / GROWTH_RECORD_DIR
    groups: list[tuple[str, list[dict]]] = []
    problems: list[str] = []
    if record_dir.is_dir():
        for path in sorted(record_dir.glob("*.json")):
            records, problem = parse_growth_records(
                path.read_text(encoding="utf-8-sig"), f"{GROWTH_RECORD_DIR}/{path.name}")
            if problem:
                problems.append(problem)
            else:
                groups.append((path.name, records or []))
    return groups, problems


def assemble_claims(root: Path, *, base_ref: str) -> list[tuple[dict, str]]:
    """Complete every growth claim standing under root:
    assign its "from" from the entry's value in the base's
    baselines (read at base_ref — the landing base, whose
    materialized baselines are the folds the landing chains
    against), staging claims on one entry in ascending-"to"
    order so each chains from the last. Returns the assembled
    [(record, file name)] in assembly order. Raises Refusal —
    nothing written — on any problem: a claim that cannot
    stand, or one naming no upward move from where its chain
    stands."""
    groups, problems = _collect_groups(root)
    if problems:
        raise Refusal("; ".join(problems))
    claims: list[tuple[str, int, dict]] = []
    for name, records in groups:
        for index, record in enumerate(records):
            if "from" not in record:
                claims.append((name, index, record))
    if not claims:
        return []
    for _, _, record in claims:
        why = claim_problem(record)
        if why:
            raise Refusal(f"a claim cannot stand: {why}. The claim form "
                          "is the record without its from: " + FORM.replace(
                              '"from": its byte count at the base, or null '
                              'for a new entry, ', ""))
    base_entries: dict[str, dict[str, int]] = {}
    for rel in BASELINES:
        text = _git_show(root, base_ref, rel)
        if text is None:
            raise Refusal(f"cannot read {rel} at {base_ref} (git show "
                          "failed) — the assembly chains against the "
                          "landing base's baselines; name it with --base")
        base_entries[rel] = parse_entries(text, rel)
    staged: dict[tuple[str, str], list[tuple[str, int, dict]]] = {}
    for item in claims:
        record = item[2]
        staged.setdefault((record["baseline"], record["path"]), []).append(item)
    assembled: list[tuple[dict, str]] = []
    rewritten: dict[str, list[dict]] = {}
    for (baseline, path), items in sorted(staged.items()):
        cursor = base_entries[baseline].get(path)
        for name, index, record in sorted(items, key=lambda i: i[2]["to"]):
            if cursor is not None and record["to"] <= cursor:
                raise Refusal(
                    f"the claim ({baseline}: {path} -> {record['to']}) "
                    f"names no upward move from where its chain stands "
                    f"at the base ({cursor}) — a claim lands with its "
                    "move, never beside it; if the move already "
                    "landed, the claim is spent and comes out")
            done = {"baseline": baseline, "path": path, "from": cursor,
                    "to": record["to"], "reason": record["reason"],
                    "issue": record["issue"]}
            why = record_problem(done)
            if why:
                raise Refusal(f"the assembled record cannot stand: {why}")
            if name not in rewritten:
                rewritten[name] = list(dict(groups)[name])
            rewritten[name][index] = done
            assembled.append((done, name))
            cursor = record["to"]
    for name, records in rewritten.items():
        (root / GROWTH_RECORD_DIR / name).write_text(
            json.dumps(records, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8")
    return assembled


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true",
                    help="re-render the ledger from its growth records")
    ap.add_argument("--assemble", action="store_true",
                    help="the landing assembly: complete every growth "
                         "claim standing in the tree — assign its from "
                         "from the entry's value in the baselines at "
                         "--base, claims on one entry staged in "
                         "ascending-to order; the ledger is not written "
                         "(it renders on main at landing)")
    ap.add_argument("--base", default="HEAD",
                    help="the ref the assembly chains against — the "
                         "landing base (default HEAD)")
    args = ap.parse_args(argv)
    if not (REPO / GROWTH_RECORD_DIR).is_dir():
        print(f"baseline_growth: the growth record population "
              f"does not stand in this tree — the populations "
              f"retired to baselines_depthdriver (issue #3230): "
              f"the ledger renders from the database through "
              f"GameRight's baselines-render, and a claim banks "
              f"as a row through the record acts, its chaining "
              f"the landing act over rows. This tool's render "
              f"and assembly are acts over the file population; "
              f"they write nothing here.")
        return 1
    if args.assemble:
        try:
            assembled = assemble_claims(REPO, base_ref=args.base)
        except Refusal as exc:
            print(f"baseline_growth: refused — {exc}", file=sys.stderr)
            return 1
        if not assembled:
            print("baseline_growth: no growth claim stands in the tree "
                  "— nothing to assemble")
            return 0
        for record, name in assembled:
            print(f"baseline_growth: assembled {record['path']} "
                  f"{record['from']} -> {record['to']} "
                  f"({GROWTH_RECORD_DIR}/{name})")
        print(f"baseline_growth: {len(assembled)} claim(s) assembled "
              f"against {args.base}; the ledger is left as it stood — "
              "it renders on main at landing from the landed growth "
              "records")
        return 0
    records, problems = collect(REPO)
    if problems:
        for problem in problems:
            print(f"baseline_growth: {problem}")
        return 1
    rendered = render_text(records)
    ledger = REPO / LEDGER
    if args.write:
        ledger.write_text(rendered, encoding="utf-8")
        print(f"baseline_growth: rendered {LEDGER} from "
              f"{len(records)} growth records")
        return 0
    current = ledger.read_text(encoding="utf-8-sig") if ledger.is_file() else None
    if current != rendered:
        print(f"baseline_growth: {LEDGER} is not the render of the "
              f"growth records in {GROWTH_RECORD_DIR}/ — it renders at landing, "
              "not by hand; run `python tools/baseline_growth.py --write` "
              "over the landed growth records to see the rendered form. "
              "On a branch this difference is the expected state until "
              "landing (issue #2211): the ledger stands as it stood at "
              "the base, and the pawl judges the branch's growth records")
        return 1
    print(f"baseline_growth: {LEDGER} is the render of its "
          f"{len(records)} growth records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
