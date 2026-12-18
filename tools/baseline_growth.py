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

The render lands as its own pull request (issue #2256):
when a landing leaves growth records unrendered on main,
the landing desk runs this on a branch off current main
and opens the render as the last step of its landing
sequence. (Until this issue a workflow carried the render
onto main by direct push; branch protection declines those
pushes, GH006, so the carry was removed and the route
became a pull request.) The baseline pawl
(tools/baseline_pawl.py) verifies a change's growth records,
and accepts a ledger difference only as that render —
the baselines and growth records standing as they stood at
the base, the ledger standing as this tool's render of
them — instead of adjudicating a hand-carried copy.

By hand: `python tools/baseline_growth.py` verifies the
committed ledger matches its growth records;
`python tools/baseline_growth.py --write` re-renders it.

Appending a record is this tool's other half (issue #2034):
until it landed, a worker hand-wrote the change's
growth record and hand-checked the chain — the record's "from"
is the baseline entry's value at the base, its "to" the
entry's standing value, byte-exact — and the form was learned
from failing reads. `--append` writes the growth record and
verifies the chain before anything is written; a malformed
record is refused with the expected form named. It does not
write the ledger (issue #2211): a branch carries growth records
only, and the ledger renders on main at landing — the union
the checks judge is computed from the growth records, never
read from a branch's copy of the ledger.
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
    """The append is refused, in plain words; nothing is written."""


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


def chain_problem(record: dict, base_entry: int | None,
                  head_entry: int | None) -> str:
    """Why the record does not chain from the base baseline to
    the standing one, or "" if it does: from is the entry's
    value at the base (null exactly when the entry did not
    stand there), to its standing value, byte-exact."""
    if head_entry is None:
        return (f"no entry for {record['path']} stands in {record['baseline']} "
                "— re-save the baseline first; a record lands with its "
                "move, never ahead of it")
    if record["to"] != head_entry:
        return (f"the record's to ({record['to']}) is not the standing entry "
                f"for {record['path']} ({head_entry}) — the record must "
                "cover the move the baseline actually made")
    if record["from"] != base_entry:
        return (f"the record's from ({record['from']}) is not the entry's "
                f"value at the base ({base_entry}) — the chain starts "
                "where the baseline stood")
    return ""


def _git_show(root: Path, ref: str, rel: str) -> str | None:
    r = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=root,
                       capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def append_record(root: Path, *, path: str, to: int, reason: str, issue: str,
                  slug: str, baseline: str | None = None,
                  frm: int | None = None, new_entry: bool = False,
                  base_ref: str = "HEAD") -> tuple[dict, str]:
    """Write the record's growth record under root; returns
    (record, growth record file name). The ledger is not
    written: it renders on main at landing (issue #2211).
    Raises Refusal — nothing written — on any problem."""
    if frm is not None and new_entry:
        raise Refusal("--from and --new-entry name two different records: "
                      "a new entry's from is null")
    head_entries: dict[str, dict[str, int]] = {}
    for rel in BASELINES:
        file = root / rel
        head_entries[rel] = parse_entries(
            file.read_text(encoding="utf-8-sig") if file.is_file() else None, rel)
    if baseline is None:
        holders = [rel for rel in BASELINES if path in head_entries[rel]]
        if len(holders) != 1:
            raise Refusal(f"{path} stands in {len(holders)} baselines, not "
                          "one — name its baseline with --baseline (one of "
                          + ", ".join(BASELINES) + "); if it stands in "
                          "none, re-save the baseline first")
        baseline = holders[0]
    base_text = _git_show(root, base_ref, baseline)
    if base_text is None and frm is None and not new_entry:
        raise Refusal(f"cannot read {baseline} at {base_ref} (git show "
                      "failed) — pass --from with the entry's byte count "
                      "at the base, or --new-entry if it did not stand")
    base_entry = (parse_entries(base_text, baseline).get(path)
                  if base_text is not None else frm)
    record = {"baseline": baseline, "path": path,
              "from": None if new_entry else (base_entry if frm is None else frm),
              "to": to, "reason": reason, "issue": issue}
    why = record_problem(record)
    if why:
        raise Refusal(f"the record cannot stand: {why}. The expected form is {FORM}")
    why = chain_problem(record, base_entry, head_entries[baseline].get(path))
    if why:
        raise Refusal(f"the chain does not verify: {why}")
    name = f"{issue.lstrip('#')}-{slug}.json"
    record_path = root / GROWTH_RECORD_DIR / name
    records: list[dict] = []
    if record_path.is_file():
        records, problem = parse_growth_records(
            record_path.read_text(encoding="utf-8-sig"), f"{GROWTH_RECORD_DIR}/{name}")
        if problem:
            raise Refusal(problem)
        records = records or []
    if record in records:
        raise Refusal(f"the record already stands in {GROWTH_RECORD_DIR}/{name}")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps(records + [record], sort_keys=True,
                                separators=(",", ":")) + "\n",
                     encoding="utf-8")
    all_records, problems = collect(root)
    if problems:
        raise Refusal("; ".join(problems))
    if record not in all_records:
        raise Refusal("the appended record does not stand in the "
                      "union of the tree's growth records")
    return record, name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true",
                    help="re-render the ledger from its growth records")
    ap.add_argument("--append", action="store_true",
                    help="append one record: write its growth record, "
                         "the chain verified; the ledger is not written "
                         "(it renders on main at landing)")
    ap.add_argument("--path", "--file", dest="path",
                    help="the baselined file whose entry rose")
    ap.add_argument("--to", "--bytes", dest="to", type=int,
                    help="the entry's standing byte count (after the re-save)")
    ap.add_argument("--reason", help="why the entry rose")
    ap.add_argument("--issue", help="the authorising issue, #1234")
    ap.add_argument("--slug",
                    help="the growth record's name slug (default: the "
                         "path's stem)")
    ap.add_argument("--baseline", default=None,
                    help="the baseline the entry stands in (default: the "
                         "one baseline holding the path)")
    ap.add_argument("--from", dest="frm", type=int, default=None,
                    help="the entry's byte count at the base (default: "
                         "read from the baseline at --base)")
    ap.add_argument("--new-entry", action="store_true",
                    help="the entry did not stand at the base: from is null")
    ap.add_argument("--base", default="HEAD",
                    help="the ref the chain starts from (default HEAD)")
    args = ap.parse_args(argv)
    if args.append:
        missing = [flag for flag, value in
                   (("--path", args.path), ("--to", args.to),
                    ("--reason", args.reason), ("--issue", args.issue))
                   if value is None]
        if missing:
            print(f"baseline_growth: --append needs {', '.join(missing)}",
                  file=sys.stderr)
            return 2
        slug = args.slug or re.sub(
            r"[^a-z0-9]+", "-", Path(args.path).stem.lower()).strip("-")
        try:
            record, name = append_record(
                REPO, path=args.path, to=args.to, reason=args.reason,
                issue=args.issue, slug=slug, baseline=args.baseline,
                frm=args.frm, new_entry=args.new_entry, base_ref=args.base)
        except Refusal as exc:
            print(f"baseline_growth: refused — {exc}", file=sys.stderr)
            return 1
        print(f"baseline_growth: {record['path']} {record['from']} -> "
              f"{record['to']} recorded in {GROWTH_RECORD_DIR}/{name}; the chain "
              "verifies, and the ledger is left as it stood — it renders "
              "on main at landing from the landed growth records")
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
