#!/usr/bin/env python3
"""Render the baseline growth ledger from its denominations.

Until issue #2179 the ledger (design/baseline-growth.json) was
hand-carried by every landing that raised a size baseline: each
PR appended its records to the one shared file, and every time
main moved under a branch a worker adjudicated the file's
conflict by textual union — PR #2171 reconciled it three times
in one flight; #2172/#2174/#2175 unioned it again. The records
are mechanical (the measuring check denominates the raise it
made: {baseline, path, from, to, reason, issue}), so the file
is derived content, and derived content renders at landing —
the shape GameRight #739 landed for its benchmark summaries
(GameRight PR #801), carried here.

The denominations are the source: design/baseline-growth.d/
holds one JSON file per change, each a list of that change's
records, in an unshared file no other change touches. This
tool renders the ledger as the union of the denominations —
files in name order, records in file order, a record standing
on more than one file standing once — in one canonical form,
so two renders of the same denominations agree byte for byte
and a second render changes nothing.

The landing carry (.github/workflows/baseline-growth.yml)
runs this on pushes to main that move a denomination and
commits the rendered ledger; the baseline pawl
(tools/baseline_pawl.py) verifies a change's denominations
and that the ledger in the tree is a render of landed
denominations, instead of adjudicating a hand-carried copy.

By hand: `python tools/baseline_growth.py` verifies the
committed ledger matches its denominations;
`python tools/baseline_growth.py --write` re-renders it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DENOM_DIR = "design/baseline-growth.d"
LEDGER = "design/baseline-growth.json"


def parse_denominations(text: str | None, rel: str) -> tuple[list[dict] | None, str]:
    """([records] | None, problem): one denomination file's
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
    """The union of denomination groups, in order: a record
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
    """(records, problems): the union of the denomination
    files standing under root, in name order."""
    denom_dir = root / DENOM_DIR
    groups: list[list[dict]] = []
    problems: list[str] = []
    if denom_dir.is_dir():
        for path in sorted(denom_dir.glob("*.json")):
            records, problem = parse_denominations(
                path.read_text(encoding="utf-8-sig"), f"{DENOM_DIR}/{path.name}")
            if problem:
                problems.append(problem)
            else:
                groups.append(records or [])
    return union_records(groups), problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true",
                    help="re-render the ledger from its denominations")
    args = ap.parse_args(argv)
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
              f"{len(records)} denomination records")
        return 0
    current = ledger.read_text(encoding="utf-8-sig") if ledger.is_file() else None
    if current != rendered:
        print(f"baseline_growth: {LEDGER} is not the render of the "
              f"denominations in {DENOM_DIR}/ — it renders at landing, "
              "not by hand; run `python tools/baseline_growth.py --write` "
              "over the landed denominations to see the rendered form")
        return 1
    print(f"baseline_growth: {LEDGER} is the render of its "
          f"{len(records)} denomination records")
    return 0


if __name__ == "__main__":
    sys.exit(main())
