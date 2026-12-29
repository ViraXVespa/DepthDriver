#!/usr/bin/env python3
"""The smoke fingerprint records' landing machinery (issue #2212).

    python tools/fingerprint_records.py check [--base REF]
    python tools/fingerprint_records.py land [--base REF]
    python tools/fingerprint_records.py verify [--allow-in-flight]
    python tools/fingerprint_records.py draft SLUG [--base REF]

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
by `land` here, in landing order. The in-flight form's lifetime
is the branch's: before the change lands, the landing act runs
`land` on its own branch and the assignment rides the landing
pull request itself as one mechanical commit, the way the
changelog's assignment commit rides its landing (issue #2470 —
the route this replaced numbered records in a follow-up pull
request after the change landed, which left the records standing
in flight on main as a prescribed debt, and two moves landing in
flight in one window wrote the later record against the wrong
base with no lawful cure). In flight the smoke corpus's fold
test reads an unnumbered record after the standing chain, which
is where it will stand when numbered; the chain check still
arbitrates a record written against a moved base, on the branch
that must reconcile it.

check is the gate's leg (run by tools/check_pr.py): over the
change against the base it names —

- a standing record edited or removed: the chain is append-only,
  and a correction lands as a new record, never as an edit;
- a record added in flight (a next- name, its `seq` null): the
  branch's authoring shape, judged for form alone;
- a record added with a standing number that is not the change's
  lawful numbering (below): numbers are assigned at landing, in
  the landing act — never taken in flight.

One change is read differently, exactly: the change's own
numbering (issue #2470, generalizing the pure numbering of issue
#2238). check reads only the records slice of a change, so the
move's code riding in the same pull request is no concern of
this read — the in-act shape IS the numbering and the move in
one pull request. A numbering is lawful when it is exactly the
assignment `land` computes over the base's standing chain for
the moves the change numbers: no standing record edited or
removed, the assigned numbers the plan's in plan order, the
base-standing in-flight files of the numbered moves removed and
no other, no base-standing in-flight record edited in place,
and no in-flight record added alongside — the two shapes never
mix in one diff. For a move whose in-flight record stands at
the base, the numbered record's authored half — every field
but `seq`, `supersedes` and `values` — must be that record's:
in the same act as its numbering, a merged in-flight record's
mechanical half may be re-recorded on the merged tree (its
correctness is the suite fold's read on the pull request's own
tree), while a re-record without its numbering stays refused.
For a move the change itself authors there is no base record to
match, and its contents are judged by the fold as in-flight
contents are. A pure numbering — the mechanical half identical
apart from `seq` — is the same read with nothing re-recorded;
it stays lawful as a rescue shape, but no surface prescribes
it as the route any longer. Any deviation is judged per file by
the rules above, so a numbering computed against a stale base
is refused and cured by standing current with main and running
`land` again, inside the same pull request. land reads the
standing chain from the branch's merge-base with origin/main —
the base check itself reads — assigns the next numbers to the
in-flight records standing in the tree, renames the files,
writes each record's `seq`, and commits the assignment as one
mechanical commit on the branch it runs on. A move's companion
records (the -territory and -workflow views of one move) share
its number, as they do in the standing chain: companions are
recognised by their stem — a trailing -territory or -workflow
whose stem also stands in the in-flight set. Distinct moves in
one landing take consecutive numbers in stem order. With no
in-flight records, land is a no-op.

verify is the landed read, the baseline pawl's --landed in this
surface's terms: over the records standing in the tree it names
a record whose `seq` is not the number its name carries, a
duplicate pin, a malformed record, and a record whose superseded
values are not the values the fold held for those cases — it was
written against the wrong base. Unless --allow-in-flight is
given it also names a record still standing in flight form: on
the landed tree the numbering has run, so nothing stands
unnumbered. It is the standalone whole-chain read — the same
contract the suite's own record load judges — run by whoever
needs the verdict over a tree as it stands: a
numbering's author before opening the pull request (with
--allow-in-flight, the tree must already fold whole), and any
read of main that asks whether a numbering is still owed.

draft is the PR-time derivation aid (issue #2100). A record is a
recorded decision (issue #859's lock): its `issues` and `note`
are authored by the worker whose change moved the closure, and
no machinery may fabricate them — so nothing here carries,
commits or numbers a record. What a worker used to transcribe
by hand out of the pin test's failure listing — up to ninety-five
fingerprint values across the three views, where one slip buys a
stale-pin red round at landing — draft derives instead. Run on
the change's tree, it folds the records standing there, derives
the live fingerprints (depthdriver.smoke.cases.derive_cases, the
derivation the suite pins against), and writes the move's
in-flight records with seq null and the pin, supersedes and
values filled: the tracked action view's supersedes are the
standings the fold holds where the drafted record will fold,
its values the live derivation; the territory and workflow
views — values_unrecorded by the chain's standing form, their
current fingerprints derived live and never pinned — take their
supersedes from the derivation on the change's base tree (the
merge-base with origin/main, or --base), derived in a scratch
worktree so the base is read as it stands, never reconstructed.
`issues` and `note` are left empty: the record is a draft until
the worker authors them, adds the attribute line draft prints
for each pin, and writes the move's stale-read test against it.
A case that derives live but stood at no base (a case the change
itself declares) has no superseded value to record and is named
in draft's output, never drafted; a case that stood at the base
and no longer derives is named the same way. The records this
surface covers are the TerritoryCaseTests populations — the
tracked action cases, the untracked action cases (the territory
view), and the workflow cases; op and command cases stand
outside it, as every standing record attests.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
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


MECHANICAL_FIELDS = ("seq", "supersedes", "values")


def _authored_half(text: str | None) -> dict | None:
    """A record's authored half, as parsed data: every field but
    the mechanical half (`seq`, `supersedes`, `values`) — the part
    a re-record must carry unchanged. None for a text that does
    not parse as a record object."""
    if text is None:
        return None
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    return {key: value for key, value in data.items()
            if key not in MECHANICAL_FIELDS}


def _is_numbering(base_files: dict[str, str | None],
                  head_files: dict[str, str | None]) -> bool:
    """Whether the change's numbering is lawful (issue #2470):
    the records it adds under standing numbers are exactly the
    assignment plan_assignments computes over the base's standing
    chain for the moves it numbers — no standing record edited or
    removed, the base-standing in-flight files of exactly the
    numbered moves removed and no other file, no record that
    stands on both sides edited, and no in-flight record added
    alongside (the authoring and numbering shapes never mix in
    one diff). For a numbered move whose in-flight record stands
    at the base, the added record's authored half must be that
    record's — its mechanical half may stand re-recorded on the
    merged tree in the same act; a move the change itself authors
    has no base record to match. Anything else is not a lawful
    numbering, and check() judges it per file."""
    removed = {name for name in base_files
               if base_files[name] is not None
               and head_files.get(name) is None}
    added = {name for name in head_files
             if head_files[name] is not None
             and base_files.get(name) is None}
    numbered_added = {name for name in added if NUMBERED.match(name)}
    if not numbered_added:
        return False
    if any(IN_FLIGHT.match(name) for name in added):
        return False
    if any(not IN_FLIGHT.match(name) for name in removed):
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
    stems = {name: NUMBERED.match(name).group(2) for name in numbered_added}
    plan = plan_assignments(
        standing, [f"next-{stem}.json" for stem in stems.values()])
    if {landed for _old, landed, _seq in plan} != numbered_added:
        return False
    base_in_flight = {name: IN_FLIGHT.match(name).group(1)
                      for name in base_files
                      if base_files[name] is not None
                      and IN_FLIGHT.match(name)}
    numbered_moves = {move_key(stem, set(stems.values()))
                      for stem in stems.values()}
    expected_removed = {
        name for name, stem in base_in_flight.items()
        if move_key(stem, set(base_in_flight.values())) in numbered_moves}
    if removed != expected_removed:
        return False
    base_by_stem = {stem: name for name, stem in base_in_flight.items()}
    for _old, landed, seq in plan:
        try:
            after = json.loads(head_files[landed])
        except (ValueError, TypeError):
            return False
        if not isinstance(after, dict) or after.get("seq") != seq:
            return False
        base_name = base_by_stem.get(stems[landed])
        if base_name is not None and _authored_half(base_files[base_name]) \
                != _authored_half(head_files[landed]):
            return False
    return True


def check(base_files: dict[str, str | None],
          head_files: dict[str, str | None], *,
          landing_head: bool = False) -> list[str]:
    """The gate's verdict over one change, as problem lines: the
    record files standing at the base and in the change, by name.
    A file absent from a side does not stand on that side. A lawful
    numbering (see _is_numbering) is the one change that may add a
    numbered record and remove an in-flight one: it is the
    landing's own mechanical assignment, read exactly. At a
    landing head (landing_head — the head contains the base ref's
    tip, issue #3095 slice 1) a record still standing in flight is
    refused by _landing_head_problems: the tip is where its
    numbering is owed."""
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
        # Added by the change: an in-flight record, or a numbered
        # record standing under a lawful numbering (read above).
        numbered = NUMBERED.match(name)
        if numbered:
            problems.append(
                f"{name}: a fingerprint record added with its standing "
                f"number ({numbered.group(1)}) already assigned, and "
                "the assignment is not the one the landing computes "
                "over the base's standing chain — a record's number is "
                "assigned in the landing act, never taken in flight: "
                f"author the record as next-{numbered.group(2)}.json "
                "with its seq null, stand current with main, and let "
                "tools/fingerprint_records.py land number it inside "
                "this change before it lands")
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
                "standing number is assigned in the landing act, not "
                "taken in flight: set seq to null and let "
                "tools/fingerprint_records.py land assign it inside "
                "the landing change")
    if landing_head:
        problems.extend(_landing_head_problems(base_files, head_files))
    return problems


def _landing_head_problems(base_files: dict[str, str | None],
                           head_files: dict[str, str | None]
                           ) -> list[str]:
    """Refuse the records still standing in flight at a landing
    head (issue #3095, slice 1). The per-file read above judges
    an in-flight record for form alone — its seq null, its name
    lawful — on every head alike, so a head containing the base
    ref's tip passed with its numbering unperformed: the one
    refusal naming an assignment was for a number taken in
    flight. At the tip the numbering is the landing's own act
    inside the change, so each record the change leaves in
    flight is refused, naming the assignment plan_assignments
    computes over the base's standing chain — the same
    recomputation a lawful numbering is claimed against. The
    shape stands down where the change does not engage the
    records: a base-standing in-flight record the change
    neither adds nor moves past (the records surface standing
    exactly as it stood) is another landing's to number, and
    a change adding an in-flight record of its own engages
    the surface by that add."""
    in_flight = sorted(
        name for name in head_files
        if head_files[name] is not None and IN_FLIGHT.match(name))
    if not in_flight:
        return []
    added = [name for name in in_flight
             if base_files.get(name) is None]
    surface_moved = set(base_files) != set(head_files) or any(
        base_files.get(name) != head_files.get(name)
        for name in set(base_files) & set(head_files))
    if not added and not surface_moved:
        return []
    standing = set()
    for name in base_files:
        match = NUMBERED.match(name)
        if match:
            standing.add(int(match.group(1)))
    plan = {old: (landed, seq) for old, landed, seq
            in plan_assignments(standing, in_flight)}
    problems: list[str] = []
    for name in in_flight:
        landed, seq = plan[name]
        problems.append(
            f"{name}: this change stands at its landing head — "
            "its head contains the base ref's tip — so the "
            "record's number is the machinery's assignment at "
            f"the landing, and the assignment over the base's "
            f"standing chain numbers it {landed} (seq {seq}): "
            "the record stands unnumbered at the tip, a landing "
            "not performed. Stand current with main and let "
            "tools/fingerprint_records.py land number it inside "
            "this change before it lands: the number is the "
            "machinery's output, verified here by recomputation, "
            "never a hand-carried number")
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
                    "the landed tree — the landing that authored it "
                    "skipped its numbering act; the assignment belongs "
                    "inside that landing's own change "
                    "(tools/fingerprint_records.py land, run on the "
                    "landing branch before it lands)")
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


def _parsed_records(files: dict[str, str | None]) -> list[dict]:
    """The record set as record dicts, in the fold's order (the
    standing records by seq, then the in-flight by pin — the order
    the suite's load reads them in). The caller has already run
    verify_records over the set, so every file parses and carries
    the fields the fold reads."""
    records = []
    for name in sorted(files):
        data = json.loads(files[name])
        records.append({"file": name, "seq": data.get("seq"),
                        "pin": data.get("pin"),
                        "supersedes": data.get("supersedes") or {},
                        "values": data.get("values") or {},
                        "values_unrecorded":
                            bool(data.get("values_unrecorded"))})
    records.sort(key=lambda r: (r["seq"] is None, r["seq"] or 0,
                                r["pin"] or ""))
    return records


def _fold_upto(records: list[dict], pin: str) -> dict[str, str]:
    """The fold of the records that fold before an in-flight record
    carrying `pin`: every standing record, then the in-flight
    records whose pins sort before it — where the drafted record
    will stand in the fold, and so the base its superseded values
    are read against."""
    fold: dict[str, str] = {}
    for rec in records:
        if rec["seq"] is None and (rec["pin"] or "") >= pin:
            break
        fold.update(rec["values"])
    return fold


def draft_pin(slug: str, view: str) -> str:
    """The PRE_* view name a move's record feeds, in the standing
    form: PRE_<SLUG>_ACTION_FINGERPRINTS for the tracked action
    view, PRE_<SLUG>_TERRITORY_ACTION_FINGERPRINTS for the
    untracked action (territory) view, PRE_<SLUG>_WORKFLOW_
    FINGERPRINTS for the workflow view."""
    stem = slug.upper().replace("-", "_")
    if view == "territory":
        return f"PRE_{stem}_TERRITORY_ACTION_FINGERPRINTS"
    return f"PRE_{stem}_{view.upper()}_FINGERPRINTS"


def draft_name(slug: str, view: str) -> str:
    """The in-flight file name for one view of a move."""
    if view == "action":
        return f"next-{slug}.json"
    return f"next-{slug}-{view}.json"


def _view_of(case_id: str, kind: str | None,
             tracked: set[str]) -> str | None:
    """The view a case belongs to in these records: the workflow
    cases form the workflow view; an action case the fold tracks
    is the tracked action view, and every other action case the
    territory view. Op and command cases stand outside this
    surface and belong to no view here."""
    if kind == "workflow" or case_id.startswith("workflow:"):
        return "workflow"
    if kind == "action" or case_id.startswith("action:"):
        return "action" if case_id in tracked else "territory"
    return None


def draft_records(slug: str, files: dict[str, str | None],
                  live: dict[str, tuple[str, str]],
                  base: dict[str, str]
                  ) -> tuple[dict[str, dict], list[str]]:
    """(drafts by file name, notes): the move's in-flight records
    with their mechanical half filled, over the record set standing
    in `files` — `live` is the change tree's derivation (case id ->
    (fingerprint, kind)) and `base` the base tree's (case id ->
    fingerprint). The tracked view's superseded values are the
    fold's standings where the drafted record will fold, its new
    values the live derivation; the unrecorded views' superseded
    values are the base derivation, their values empty under
    values_unrecorded, as the standing companions carry. Cases
    that stand at neither fold nor base, or at the base but no
    longer live, are named in the notes and never drafted — a
    record for them is authored by hand, as move 4's was."""
    records = _parsed_records(files)
    full_fold: dict[str, str] = {}
    for rec in records:
        full_fold.update(rec["values"])
    tracked: set[str] = set(full_fold)
    standing_pins = {rec["pin"]: rec["file"] for rec in records}
    notes: list[str] = []
    drafts: dict[str, dict] = {}

    fold = _fold_upto(records, draft_pin(slug, "action"))
    if draft_pin(slug, "action") in standing_pins:
        notes.append(
            f"{standing_pins[draft_pin(slug, 'action')]}: a record "
            "feeding this move's action pin already stands — draft "
            "wrote nothing for the tracked view")
    else:
        moved = {case: (fold[case], live[case][0]) for case in fold
                 if case in live and live[case][0] != fold[case]}
        for case in sorted(set(fold) - set(live)):
            notes.append(
                f"{case}: a tracked case that no longer derives — "
                "its standing value stays in the fold; the record "
                "for its removal is authored by hand, not drafted")
        for case in sorted(
                c for c in live
                if _view_of(c, live[c][1], tracked) == "action"
                and c in tracked and c not in fold
                and live[c][0] != full_fold[c]):
            notes.append(
                f"{case}: a tracked case pinned by an in-flight "
                "record that folds after this move's pin, and this "
                "change moves it too — the pair is re-recorded on "
                "the merged tree, not drafted against a fold that "
                "has not landed")
        if moved:
            drafts[draft_name(slug, "action")] = {
                "issues": [], "note": "",
                "pin": draft_pin(slug, "action"), "seq": None,
                "supersedes": {c: old for c, (old, _n) in moved.items()},
                "values": {c: new for c, (_o, new) in moved.items()}}
            later = [rec for rec in records if rec["seq"] is None
                     and (rec["pin"] or "") > draft_pin(slug, "action")
                     and set(rec["values"]) & set(moved)]
            for rec in later:
                notes.append(
                    f"{rec['file']}: an in-flight record standing "
                    "after this move's pin also moves cases this "
                    "draft records — the chain check arbitrates the "
                    "pair on the merged tree, and the second record "
                    "is re-recorded there")

    live_ids = set(live) | set(base)
    for view in ("territory", "workflow"):
        if draft_pin(slug, view) in standing_pins:
            notes.append(
                f"{standing_pins[draft_pin(slug, view)]}: a record "
                f"feeding this move's {view} pin already stands — "
                "draft wrote nothing for that view")
            continue
        view_cases = {c for c in live_ids
                      if _view_of(c, live.get(c, (None, None))[1],
                                  tracked) == view}
        moved = {c: base[c] for c in view_cases
                 if c in base and c in live and live[c][0] != base[c]}
        for case in sorted(c for c in view_cases
                           if c in live and c not in base):
            notes.append(
                f"{case}: a {view} case the change declares — it "
                "stood at no base, so no superseded value exists to "
                "record; a record for it is authored by hand, not "
                "drafted")
        for case in sorted(c for c in view_cases
                           if c in base and c not in live):
            notes.append(
                f"{case}: a {view} case that no longer derives — "
                "its last values stand in the earlier records; no "
                "record is drafted for its removal")
        if moved:
            drafts[draft_name(slug, view)] = {
                "issues": [], "note": "",
                "pin": draft_pin(slug, view), "seq": None,
                "supersedes": moved, "values": {},
                "values_unrecorded": True}
    return drafts, notes


_DERIVE_SNIPPET = (
    "import json, sys; sys.path.insert(0, '.'); "
    "from depthdriver.smoke.cases import derive_cases; "
    "print(json.dumps({c.id: c.fingerprint for c in derive_cases()}))")


def _derive_here() -> dict[str, tuple[str, str]]:
    """The live derivation on this tree: case id -> (fingerprint,
    kind), from the package this tool stands in."""
    sys.path.insert(0, str(REPO))
    from depthdriver.smoke.cases import derive_cases
    return {c.id: (c.fingerprint, c.kind) for c in derive_cases()}


def _derive_at(ref: str) -> tuple[dict[str, str], str]:
    """(derivation, problem): the fingerprints the cases derive at
    `ref`, read by running that tree's own package in a scratch
    worktree — the base read as it stands, never reconstructed
    from this tree's code."""
    tmp = Path(tempfile.mkdtemp(prefix="fingerprint-draft-"))
    worktree = tmp / "tree"
    try:
        added = _git("worktree", "add", "--detach", str(worktree), ref)
        if added.returncode != 0:
            return {}, (added.stderr or added.stdout).strip()
        run = subprocess.run([sys.executable, "-c", _DERIVE_SNIPPET],
                             cwd=worktree, capture_output=True, text=True)
        if run.returncode != 0:
            return {}, (run.stderr or run.stdout).strip()[-600:]
        return json.loads(run.stdout), ""
    finally:
        _git("worktree", "remove", "--force", str(worktree))
        shutil.rmtree(tmp, ignore_errors=True)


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
                 "(the merge-base with origin/main)")
    sub.add_parser("verify").add_argument(
        "--allow-in-flight", action="store_true",
        help="permit records standing in flight form (the read over "
             "a tree whose numbering has not run yet)")
    draft = sub.add_parser("draft")
    draft.add_argument(
        "slug",
        help="the move's slug: the issue number, or a short word "
             "for a multi-issue move (next-<slug>.json)")
    draft.add_argument(
        "--base", default=None,
        help="the ref the unrecorded views' superseded values are "
             "derived at (the merge-base with origin/main)")
    args = ap.parse_args(argv)

    if args.verb == "draft":
        files = _head_files()
        problems = verify_records(files, allow_in_flight=True)
        if problems:
            for problem in problems:
                print(f"fingerprint_records: {problem}")
            print("fingerprint_records: the record set standing in "
                  "this tree does not fold whole — draft reads its "
                  "superseded values from that fold, so it writes "
                  "nothing over a broken chain", file=sys.stderr)
            return 1
        names = [draft_name(args.slug, view)
                 for view in ("action", "territory", "workflow")]
        standing = [name for name in names if name in files]
        if standing:
            print("fingerprint_records: " + ", ".join(standing) +
                  " already stand(s) in the tree — a record for this "
                  "move is already drafted or authored; draft does "
                  "not overwrite a record", file=sys.stderr)
            return 2
        base_ref = args.base or _merge_base()
        if base_ref is None:
            print("fingerprint_records: no merge-base with origin/main "
                  "(fetch it, or pass --base REF)", file=sys.stderr)
            return 2
        try:
            live = _derive_here()
        except ImportError:
            print("fingerprint_records: the smoke case derivation "
                  "is not importable from this interpreter — run "
                  "draft with the repo venv's python, the interpreter "
                  "the suite itself runs under", file=sys.stderr)
            return 2
        base, problem = _derive_at(base_ref)
        if problem:
            print("fingerprint_records: the derivation at the base "
                  f"({base_ref}) did not run: {problem}",
                  file=sys.stderr)
            return 2
        drafts, notes = draft_records(args.slug, files, live, base)
        records_dir = REPO / RECORDS_DIR
        for name in names:
            if name not in drafts:
                continue
            (records_dir / name).write_text(
                json.dumps(drafts[name], indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
            view = ("action" if name == names[0]
                    else name[len(f"next-{args.slug}-"):-len(".json")])
            count = len(drafts[name]["supersedes"])
            print(f"fingerprint_records: drafted {name} "
                  f"({count} case{'s' if count != 1 else ''}) — "
                  f"pin {drafts[name]['pin']}")
            print("    in test_smoke.py, beside the standing "
                  "attributes:")
            print(f"    {drafts[name]['pin']} = "
                  f"_PRE_PINS[\"{drafts[name]['pin']}\"]")
        if not drafts:
            print("fingerprint_records: no case's fingerprint "
                  "differs from the fold or the base derivation — "
                  "this change moves no fingerprint, and no record "
                  "is owed")
        else:
            print("fingerprint_records: the drafts carry their "
                  "mechanical half only — author each record's "
                  "issues and note, and write the move's stale-read "
                  "test against its pin, before the change is "
                  "opened")
        for note in notes:
            print(f"fingerprint_records: note: {note}")
        return 0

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
        tip = _git("merge-base", "--is-ancestor",
                   args.base or "origin/main", "HEAD")
        problems = check(_tree_files(base), _head_files(),
                         landing_head=tip.returncode == 0)
        if problems:
            for problem in problems:
                print(f"fingerprint_records: {problem}")
            return 1
        print("fingerprint_records: no standing number carried in flight, "
              "and no standing record edited")
        return 0

    # land: the assignment is computed over the standing chain at
    # the branch's merge-base with origin/main — the base check
    # reads — so the branch stands current with main when land
    # runs, and the number it writes is the number the gate
    # computes for this change.
    base = args.base or _merge_base()
    if base is None:
        print("fingerprint_records: no merge-base with origin/main "
              "(fetch it, or pass --base REF)", file=sys.stderr)
        return 2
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
