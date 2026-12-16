#!/usr/bin/env python3
"""The smoke fingerprint records' landing machinery (issue #2212).

    python tools/fingerprint_records.py check [--base REF]
    python tools/fingerprint_records.py land [--base REF]
    python tools/fingerprint_records.py verify [--allow-in-flight]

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
  flight;
- a standing record edited or removed: the chain is append-only,
  and a correction lands as a new record, never as an edit.

One change is read differently, exactly: a pure numbering, the
landing's own mechanical assignment standing alone in a pull
request (issue #2238). A change lands with its records still in
flight form; the numbering then lands as its own pull request —
a branch off current main, `land` run on it, the pull request
carrying only the assignment — opened by the desk that landed
the move as the last step of its landing sequence, the way the
changelog's land step is a worker-run step. (The first shape
tried was a carry workflow pushing the assignment to main
directly, the baseline growth ledger's route; branch protection
with its required status checks declines a direct push that
brings no checks, so that route cannot land — the pull request
is the route.) check accepts a numbering only when it is
exactly the assignment `land` computes over the base's standing
chain: every removed record an in-flight record standing at the
base, nothing standing edited, each added record the removed
record itself with only its `seq` written. Any deviation — a
number the plan does not assign over the merge-base, a record
whose contents moved with its number, another change riding
along — is judged per file by the rules above, so a numbering
computed against a stale base is refused and cured by running
`land` again on the moved base, the changelog mode's collision
cure confined to a pull request whose only content is the
numbering. land reads the standing chain's highest number from
the base (origin/main, fetched — landing order is main's
order), assigns the next numbers to the in-flight records
standing in the tree, renames the files, writes each record's
`seq`, and commits the assignment as one mechanical commit. A
move's companion records (the -territory and -workflow views of
one move) share its number, as they do in the standing chain:
companions are recognised by their stem — a trailing -territory
or -workflow whose stem also stands in the in-flight set.
Distinct moves in one landing take consecutive numbers in stem
order. With no in-flight records, land is a no-op.

verify is the landed read, the baseline pawl's --landed in this
surface's terms: over the records standing in the tree it names
a record whose `seq` is not the number its name carries, a
duplicate pin, a malformed record, and a record whose superseded
values are not the values the fold held for those cases — it was
written against the wrong base. Unless --allow-in-flight is
given it also names a record still standing in flight form: on
the landed tree the numbering has run, so nothing stands
unnumbered. It is the standalone whole-chain read — the suite's
load judges the same contract inside tests/unit/test_smoke.py —
run by whoever needs the verdict over a tree as it stands: a
numbering's author before opening the pull request (with
--allow-in-flight, the tree must already fold whole), and any
read of main that asks whether a numbering is still owed.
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
FINGERPRINT_VALUE = re.compile(r"^[0-9a-f]{16}$")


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


def _is_numbering(base_files: dict[str, str | None],
                  head_files: dict[str, str | None]) -> bool:
    """Whether the change is a pure numbering: every record it
    removes is an in-flight record standing at the base, it edits
    no record that stands on both sides, and the records it adds
    are exactly the assignment plan_assignments computes over the
    base's standing chain for those in-flight records — each added
    record the removed record itself, its contents identical
    apart from the `seq` the assignment writes. Anything else is
    not a numbering, and check() judges it per file."""
    removed = [name for name in base_files
               if base_files[name] is not None
               and head_files.get(name) is None]
    if not removed or not all(IN_FLIGHT.match(name) for name in removed):
        return False
    if any(name in head_files and head_files[name] is not None
           and base_files[name] is not None
           and head_files[name] != base_files[name] for name in base_files):
        return False
    standing = set()
    for name in base_files:
        match = NUMBERED.match(name)
        if match:
            standing.add(int(match.group(1)))
    plan = plan_assignments(standing, sorted(removed))
    added = {name for name in head_files
             if head_files[name] is not None
             and base_files.get(name) is None}
    if added != {landed for _old, landed, _seq in plan}:
        return False
    for old, landed, seq in plan:
        try:
            before = json.loads(base_files[old])
            after = json.loads(head_files[landed])
        except (ValueError, TypeError):
            return False
        if not isinstance(before, dict) or not isinstance(after, dict):
            return False
        before["seq"] = seq
        if before != after:
            return False
    return True


def check(base_files: dict[str, str | None],
          head_files: dict[str, str | None]) -> list[str]:
    """The gate's verdict over one change, as problem lines: the
    record files standing at the base and in the change, by name.
    A file absent from a side does not stand on that side. A pure
    numbering (see _is_numbering) is the one change that may add a
    numbered record and remove an in-flight one: it is the
    landing's own mechanical assignment, read exactly."""
    if _is_numbering(base_files, head_files):
        return []
    problems: list[str] = []
    for name in sorted(set(base_files) | set(head_files)):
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


def verify_records(files: dict[str, str | None],
                   allow_in_flight: bool) -> list[str]:
    """The landed read over one tree's records, as problem lines:
    the record files standing in the tree, by name. Every record
    is read the way the suite's load reads it (a landed record's
    `seq` is the number its name carries, a pin is fed by one
    record, the supersedes/values tables map cases to
    fingerprints, a move changes the cases it records), then the
    set is folded in landing order and a record whose superseded
    values are not the values the fold held is named — it was
    written against the wrong base. Unless allow_in_flight is
    given, a record standing in flight form is named too: on the
    landed tree the numbering has run."""
    problems: list[str] = []
    records: list[dict] = []
    seen_pins: dict[str, str] = {}
    for name in sorted(files):
        text = files[name]
        if text is None:
            problems.append(f"{name}: the file does not stand")
            continue
        try:
            data = json.loads(text)
        except ValueError as exc:
            problems.append(f"{name}: cannot be read as JSON: {exc}")
            continue
        if not isinstance(data, dict):
            problems.append(f"{name}: a fingerprint record is a JSON object")
            continue
        seq = data.get("seq")
        numbered = NUMBERED.match(name)
        if numbered:
            if not isinstance(seq, int) or isinstance(seq, bool) \
                    or seq != int(numbered.group(1)) or seq < 1:
                problems.append(
                    f"{name}: a landed record's seq is the standing "
                    "number its name carries")
        elif IN_FLIGHT.match(name):
            if seq is not None:
                problems.append(
                    f"{name}: an in-flight record carries no standing "
                    "number — its seq is null until the landing assigns it")
            elif not allow_in_flight:
                problems.append(
                    f"{name}: a record still stands in flight form on "
                    "the landed tree — its numbering has not landed; "
                    "the assignment lands as its own pull request "
                    "(tools/fingerprint_records.py land, on a branch "
                    "off main), never hand-numbered inside another "
                    "change")
        else:
            problems.append(
                f"{name}: a fingerprint record is named NNN-<slug>.json "
                "once landed, next-<slug>.json in flight")
        pin = data.get("pin")
        if not isinstance(pin, str) or not pin.endswith("_FINGERPRINTS"):
            problems.append(
                f"{name}: a record's pin names the PRE_* view it feeds")
        elif pin in seen_pins:
            problems.append(
                f"{name}: pin {pin} is already fed by {seen_pins[pin]}")
        else:
            seen_pins[pin] = name
        tables: dict[str, dict] = {}
        for field in ("supersedes", "values"):
            table = data.get(field)
            if not isinstance(table, dict) or not all(
                    isinstance(k, str) and isinstance(v, str)
                    and FINGERPRINT_VALUE.match(v)
                    for k, v in table.items()):
                problems.append(
                    f"{name}: {field} maps case ids to fingerprints "
                    "(16 lower-case hex characters)")
                table = {}
            tables[field] = table
        if data.get("values_unrecorded"):
            if tables["values"]:
                problems.append(
                    f"{name}: values_unrecorded is declared but values "
                    "are present — a case whose current fingerprint is "
                    "not baseline-pinned records only what it superseded")
        elif set(tables["values"]) != set(tables["supersedes"]):
            problems.append(
                f"{name}: a move records new values for exactly the "
                "cases it superseded — the two key sets differ")
        elif any(tables["values"][c] == old
                 for c, old in tables["supersedes"].items()):
            case = next(c for c, old in tables["supersedes"].items()
                        if tables["values"][c] == old)
            problems.append(
                f"{name}: {case} is recorded with the same fingerprint "
                "before and after the move — a move that changes "
                "nothing is not a move")
        fork = data.get("forked_from")
        if fork is not None and (not isinstance(fork, int)
                                 or isinstance(fork, bool) or fork < 1
                                 or (seq is not None and fork >= seq)):
            problems.append(
                f"{name}: forked_from names an earlier move's seq")
        records.append({"file": name, "seq": seq, "pin": pin,
                        "supersedes": tables["supersedes"],
                        "values": tables["values"],
                        "values_unrecorded": bool(data.get("values_unrecorded")),
                        "forked_from": fork})
    if problems:
        return problems
    # The fold, in landing order: the standing records by seq
    # (ties by pin), then any in-flight records by pin — the order
    # the suite's load reads them in.
    records.sort(key=lambda r: (r["seq"] is None, r["seq"] or 0,
                                r["pin"] or ""))
    fold: dict[str, str] = {}
    by_seq: dict[int, dict] = {}
    for index, rec in enumerate(records):
        sup = rec["supersedes"]
        if index == 0:
            if set(sup) != set(rec["values"]):
                problems.append(
                    f"{rec['file']}: the first move's superseded values "
                    "are the whole baseline population — the fold "
                    "starts there")
        elif not rec["values_unrecorded"]:
            fork = rec["forked_from"]
            if fork is not None and fork not in by_seq:
                problems.append(
                    f"{rec['file']}: forked_from names move {fork}, "
                    "which does not stand in this record set")
            for case, old in sup.items():
                if fork is not None and case in by_seq.get(fork, {}).get(
                        "supersedes", {}):
                    held = by_seq[fork]["supersedes"][case]
                    base = f"the fork it declares (move {fork})"
                else:
                    held = fold.get(case)
                    base = "the fold of the moves before it"
                if held != old:
                    problems.append(
                        f"{rec['file']}: {case} is recorded as "
                        f"superseding {old}, but {base} held {held} — "
                        "the record was written against the wrong "
                        "base; re-record it on the merged tree")
        fold.update(rec["values"])
        if rec["seq"] is not None:
            by_seq[rec["seq"]] = rec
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
    sub.add_parser("verify").add_argument(
        "--allow-in-flight", action="store_true",
        help="permit records standing in flight form (the read over "
             "a tree whose numbering has not run yet)")
    args = ap.parse_args(argv)

    if args.verb == "verify":
        problems = verify_records(_head_files(), args.allow_in_flight)
        if problems:
            for problem in problems:
                print(f"fingerprint_records: {problem}")
            return 1
        print("fingerprint_records: the records fold whole"
              + (" (in flight and all)" if args.allow_in_flight else
                 ", and nothing stands in flight"))
        return 0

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
