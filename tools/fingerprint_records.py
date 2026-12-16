#!/usr/bin/env python3
"""The smoke fingerprint records' landing machinery (issue #2212).

    python tools/fingerprint_records.py check [--base REF]
    python tools/fingerprint_records.py land [--base REF]

The records in tests/unit/smoke_fingerprints/ are an append-only
chain whose standing numbers (NNN-<slug>.json, the record's `seq`)
are the chain's order. Numbers used to be assigned in flight: a
branch took the next seq off its own fork base, so two branches in
flight at once took the same number, and a third branch that forked
after one of them landed had the second one's record interposed
under its own — the chain broke on the prospective merge tree of a
later, innocent branch (PR #2203's two red shards were exactly
this: records 071/071/072 across three branches), and the cure was
a hand re-record on the merged tree.

So, like the changelog's labelled mode (issue #2180), a record is
authored in flight under an unnumbered name — next-<slug>.json,
its `seq` null — and the standing number is assigned at landing,
by `land` here, in landing order, as its own mechanical commit.
In flight the fold (tests/unit/test_smoke.py) reads an unnumbered
record after the standing chain, which is where it will stand
when numbered; the chain check still arbitrates a record written
against a moved base, on the branch that must reconcile it.

check is the gate's leg (run by tools/check_pr.py): over the
change against the base it names —

- a record added with a standing number (a NNN- name, or a `seq`
  that is not null): numbers are assigned at landing, not in
  flight — except the assignment itself: an in-flight record at
  the base whose numbered form stands in the change, the record
  inside identical but for the `seq` the landing wrote, is a
  landing, not an addition, and its in-flight name is not a
  removal. A numbered form whose record moved beyond the `seq`
  is named on both sides, as an edit wearing a rename's clothes
  would be;
- a standing record edited or removed: the chain is append-only,
  and a correction lands as a new record, never as an edit.

land runs on the landing branch, after the change is committed:
it reads the standing chain's highest number from the base
(origin/main, fetched — landing order is main's order), assigns
the next numbers to the branch's in-flight records, renames the
files, writes each record's `seq`, and commits the assignment as
one mechanical commit. A move's companion records (the -territory
and -workflow views of one move) share its number, as they do in
the standing chain: companions are recognised by their stem — a
trailing -territory or -workflow whose stem also stands in the
in-flight set. Distinct moves in one landing take consecutive
numbers in stem order. With no in-flight records, land is a no-op.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RECORDS_DIR = "tests/unit/smoke_fingerprints"

NUMBERED = re.compile(r"^(\d{3})-(.+)\.json$")
IN_FLIGHT = re.compile(r"^next-(.+)\.json$")
COMPANIONS = ("-territory", "-workflow")


def record_seq(text: str | None) -> tuple[int | None, str]:
    """(seq | None, problem): the `seq` a record's text carries —
    None for an in-flight record (seq null or absent) and for an
    unreadable text, with the problem stated for the latter."""
    if text is None:
        return None, "the file does not stand"
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"cannot be read as JSON: {exc}"
    if not isinstance(data, dict):
        return None, "a fingerprint record is a JSON object"
    seq = data.get("seq")
    if seq is not None and (not isinstance(seq, int) or isinstance(seq, bool)):
        return None, "a record's seq is a positive integer or null"
    return seq, ""


def _landing_pair(base_name: str, base_text: str | None,
                  head_files: dict[str, str | None]) -> str | None:
    """The numbered head file a base in-flight record landed as, or
    None: the same slug under a standing number, the record inside
    identical but for the `seq` the landing wrote. Anything else —
    a moved note, a changed value — is not the land act, and the
    caller names the removal and the addition as it always has."""
    match = IN_FLIGHT.match(base_name)
    if not match or base_text is None:
        return None
    try:
        base_data = json.loads(base_text)
    except ValueError:
        return None
    if not isinstance(base_data, dict) or base_data.get("seq") is not None:
        return None
    for name, text in head_files.items():
        numbered = NUMBERED.match(name)
        if not numbered or numbered.group(2) != match.group(1) or text is None:
            continue
        try:
            head_data = json.loads(text)
        except ValueError:
            continue
        if not isinstance(head_data, dict):
            continue
        if head_data.get("seq") != int(numbered.group(1)):
            continue
        landed = dict(base_data)
        landed["seq"] = head_data["seq"]
        if landed == head_data:
            return name
    return None


def check(base_files: dict[str, str | None],
          head_files: dict[str, str | None]) -> list[str]:
    """The gate's verdict over one change, as problem lines: the
    record files standing at the base and in the change, by name.
    A file absent from a side does not stand on that side. A base
    in-flight record and its numbered head form, identical but
    for the assigned `seq`, are one landing (see _landing_pair)
    and are named on neither side."""
    problems: list[str] = []
    pairs: dict[str, str] = {}
    for name, text in base_files.items():
        landed = _landing_pair(name, text, head_files)
        if landed is not None:
            pairs[name] = landed
    landed_names = set(pairs.values())
    for name in sorted(set(base_files) | set(head_files)):
        if name in pairs or name in landed_names:
            continue
        base_text, head_text = base_files.get(name), head_files.get(name)
        if base_text is not None and head_text is None:
            problems.append(
                f"{name}: a standing fingerprint record was removed — "
                "the chain is append-only; a correction lands as a new "
                "record, never as a removal")
            continue
        if base_text is not None and head_text != base_text:
            problems.append(
                f"{name}: a standing fingerprint record was edited — "
                "the chain is append-only; a correction lands as a new "
                "record, never as an edit")
            continue
        if base_text is not None:
            continue
        # Added by the change: it must be an in-flight record.
        numbered = NUMBERED.match(name)
        if numbered:
            problems.append(
                f"{name}: a fingerprint record added with its standing "
                f"number ({numbered.group(1)}) already assigned — records "
                "are numbered at landing, not in flight: author it as "
                f"next-{numbered.group(2)}.json with its seq null, and "
                "tools/fingerprint_records.py land assigns the number "
                "when the change lands")
            continue
        if not IN_FLIGHT.match(name):
            problems.append(
                f"{name}: a fingerprint record is named next-<slug>.json "
                "in flight (NNN-<slug>.json once it has landed)")
            continue
        seq, problem = record_seq(head_text)
        if problem:
            problems.append(f"{name}: {problem}")
        elif seq is not None:
            problems.append(
                f"{name}: an in-flight record carries seq {seq} — the "
                "standing number is assigned at landing, not in flight: "
                "set seq to null and let tools/fingerprint_records.py "
                "land assign it")
    return problems


def move_key(stem: str, stems: set[str]) -> str:
    """The move an in-flight record's stem belongs to: a companion's
    stem (-territory / -workflow) folds to the move's own stem when
    that stem also stands in the set, as the standing chain's
    companions share their move's number; any other stem is its own
    move."""
    for suffix in COMPANIONS:
        if stem.endswith(suffix) and stem[: -len(suffix)] in stems:
            return stem[: -len(suffix)]
    return stem


def plan_assignments(standing: set[int],
                     in_flight: list[str]) -> list[tuple[str, str, int]]:
    """[(file, landed file, seq)]: the numbers a landing assigns to
    the in-flight record files present, in assignment order — moves
    in stem order, each move's files together, consecutive numbers
    from the standing chain's next."""
    stems = {}
    for name in in_flight:
        match = IN_FLIGHT.match(name)
        if match:
            stems[name] = match.group(1)
    moves: dict[str, list[str]] = {}
    for name, stem in stems.items():
        moves.setdefault(move_key(stem, set(stems.values())), []).append(name)
    nxt = max(standing, default=0) + 1
    plan: list[tuple[str, str, int]] = []
    for move in sorted(moves):
        own_first = sorted(moves[move],
                           key=lambda n: (stems[n] != move, n))
        for name in own_first:
            plan.append((name, f"{nxt:03d}-{stems[name]}.json", nxt))
        nxt += 1
    return plan


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO,
                          capture_output=True, text=True)


def _merge_base() -> str | None:
    r = _git("merge-base", "origin/main", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else None


def _tree_files(ref: str) -> dict[str, str | None]:
    """The record files standing at a ref, name -> text."""
    r = _git("ls-tree", "-r", "--name-only", ref, "--", RECORDS_DIR)
    files: dict[str, str | None] = {}
    if r.returncode != 0:
        return files
    for rel in sorted(r.stdout.splitlines()):
        if rel.endswith(".json"):
            shown = _git("show", f"{ref}:{rel}")
            files[Path(rel).name] = shown.stdout if shown.returncode == 0 else None
    return files


def _head_files() -> dict[str, str | None]:
    files: dict[str, str | None] = {}
    records = REPO / RECORDS_DIR
    if records.is_dir():
        for path in sorted(records.glob("*.json")):
            files[path.name] = path.read_text(encoding="utf-8-sig")
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    for verb in ("check", "land"):
        sub.add_parser(verb).add_argument(
            "--base", default=None,
            help="the ref the standing chain is read from "
                 "(check: merge-base with origin/main; land: origin/main)")
    args = ap.parse_args(argv)

    if args.verb == "check":
        base = args.base or _merge_base()
        if base is None:
            print("fingerprint_records: no merge-base with origin/main "
                  "(fetch it, or pass --base REF)", file=sys.stderr)
            return 2
        problems = check(_tree_files(base), _head_files())
        if problems:
            for problem in problems:
                print(f"fingerprint_records: {problem}")
            return 1
        print("fingerprint_records: no standing number carried in flight, "
              "and no standing record edited")
        return 0

    # land
    base = args.base or "origin/main"
    dirty = _git("status", "--porcelain", "--", RECORDS_DIR)
    if dirty.returncode != 0 or dirty.stdout.strip():
        print("fingerprint_records: the records directory has uncommitted "
              "changes — commit the record first; the land step only "
              "numbers committed records", file=sys.stderr)
        return 2
    standing = set()
    for name in _tree_files(base):
        match = NUMBERED.match(name)
        if match:
            standing.add(int(match.group(1)))
    head = _head_files()
    in_flight = [name for name in head if IN_FLIGHT.match(name)]
    if not in_flight:
        print("fingerprint_records: no in-flight records; nothing to land")
        return 0
    plan = plan_assignments(standing, in_flight)
    records = REPO / RECORDS_DIR
    for name, landed, seq in plan:
        if (records / landed).exists():
            print(f"fingerprint_records: {landed} already stands in the "
                  "tree — the assignment read a stale base; fetch and "
                  "rebase onto current main, then land again",
                  file=sys.stderr)
            return 2
    lines = []
    for name, landed, seq in plan:
        data = json.loads(head[name])
        data["seq"] = seq
        (records / landed).write_text(
            json.dumps(data, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        (records / name).unlink()
        _git("add", "--", f"{RECORDS_DIR}/{name}", f"{RECORDS_DIR}/{landed}")
        lines.append(f"({name} -> {landed})")
    seqs = sorted({seq for _name, _landed, seq in plan})
    span = f"{seqs[0]:03d}" if len(seqs) == 1 else f"{seqs[0]:03d}-{seqs[-1]:03d}"
    message = f"fingerprint records: assign {span} at landing " + " ".join(lines)
    committed = _git("commit", "-m", message, "--",
                     *[f"{RECORDS_DIR}/{name}" for name, _l, _s in plan],
                     *[f"{RECORDS_DIR}/{landed}" for _n, landed, _s in plan])
    if committed.returncode != 0:
        print(f"fingerprint_records: the assignment commit failed: "
              f"{committed.stderr.strip()}", file=sys.stderr)
        return 2
    print(f"fingerprint_records: assigned {span} at landing "
          + " ".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
