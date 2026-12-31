#!/usr/bin/env python3
"""Fail when a size baseline's move stands without its record.

The banks stand in records form (issue #2935, GameRight
#2027's claims form adopted): a baseline's decisions are
chained records under state/baseline-records/<baseline>/ —
one file per decision, its identity the digest of its
canonical form — and the baseline JSON is the fold of the
records, materialized by the landing act. A branch does not
write chained records and does not carry the fold: a save in
a branch writes **claims** — the decision (baseline, kind,
key, entry) with no "after", one file per changed entry —
and the landing act chains the claims from their entries'
standing heads, in landing order, and materializes the fold
in the same act. The growth ledger's records divide the
same way: a branch authors a growth record as a claim (the
decision — baseline, path, to, reason, issue — with no
"from"), and the landing assembly assigns its "from" from
the entry's value in the landing base's chain, so the
record chains where the chain stands when it lands, never
where a moving base stood when it was written.

This pawl (issue #1730's office, restated to the claims
form) judges the records surface of a change:

- In a branch change (the baseline JSONs stand as they
  stood at the base): records added for a baseline stand as
  claims only, in the records grammar — a chained record
  written in a branch is refused, chaining is the landing
  act's; a record file that stood at the base, edited or
  removed, fails — records are append-only in a branch.
  Growth records added stand as claims (no "from"); a
  growth record carrying its "from" in a branch is the old
  hand-chained form and is refused with the claim form
  named; a claim naming no upward move from where its
  entry's chain stands at the base fails.
- In a landing change (the fold moved, or chained records
  stand added): the act is judged whole — no claim stands
  unchained at the head; every claim that stood at the base
  is chained by a record carrying its decision; the fold of
  the head's records stands whole (one head per entry,
  nothing detached) and each baseline JSON is the fold's
  exact materialized text; the growth records the act
  carries are assembled — each added record complete, and
  the records added for one entry chain byte-exact from
  the entry's value in the base's chain to its value in
  the head's chain, in stages if the act banked it in
  stages. The ledger may stand as it stood (the render is
  the landing act's last step, below) or move as the render.
- A landing change is judged in the landing-head mode
  besides (issue #3053, re-formed by issue #3069): the
  pawl recomputes the growth assembly outright from the
  base's chain and the change's claims — assigning each
  growth claim's "from" as the landing assembly assigns
  it — and claims the head's assembled records as that
  recomputation; an assembled record the recomputation
  does not produce is a hand composition and is refused
  with the record named, as is one it produces that the
  head lacks. The records chain it judges in the
  machinery's form instead: the change's added records,
  per entry, a single-after chain from the entry's
  standing head at the base, in the order they stand —
  the store's successive saves write history order,
  which no canonical re-chaining reproduces, so no
  re-serialization of the records is the verdict's to
  demand — with the history guard over the chain's end:
  the final added record for an entry carries the base
  head entry's raises steps whole, in order, as a
  prefix of its own, so a landing appends an entry's
  history and never truncates or reorders it at the
  chain's head. A "resolve" record, or one chaining
  from more than one head, is a composition, not a
  chaining, and refuses as before: the chaining writes
  none, so the fork cure re-forms (re-state the claim
  so the machinery chains it, or the decision goes to
  a weighing). The mode is GameRight #2325's
  landing-head form carried to the baseline family:
  the verdict does not merely check the assembly's
  consistency; it recomputes what the machinery
  produces outright and judges the rest in the
  machinery's own form.
- The ledger (design/baseline-growth.json) is not
  hand-carried (issue #2179): it renders at landing from
  the union of landed growth records
  (tools/baseline_growth.py). A change that is neither a
  landing nor the render may not move it; the render
  itself — the ledger the byte-exact render of the base's
  growth records, nothing else in the surface moved — is
  accepted exactly, as before (issue #2256).

The change read also takes the tip fact (issue #3095,
slice 1): a head containing the base ref's tip is judged
as a landing head — a change that moves the surface there
stands in the landing form whatever its shape, and a
landing there that moves growth records carries the
ledger as the render of its head's records.

The landed read (--landed, issue #2187's blind-side cure)
judges the tree as it stands: the folds stand whole, the
JSONs are their folds' materialized text, no claim stands
unchained and no growth claim unassembled (the landing
act's lag, permitted only under --allow-unrendered, the
landing render's pre-render read, and named either way), and
the ledger is the render of the tree's growth records,
with a record standing in the ledger that no growth
record carries named as hand-carried.

The database form (issue #3230, GameRight #2976's Step 3
cutover): the populations crossed to baselines_depthdriver
— 2,660 records, 1,719 growth entries, 83 layer relations,
digest-proved against the files before any file moved —
and the tree carries the renders: the fold JSONs and the
ledger, rendered from the database. The pawl is repointed
to that form, never stood down: the form is read from
each side's tree at the read site — the working tree's
files for a head, the ref's tree for a base — and handed
to the judgements as a fact, never configured; a side
whose record populations do not stand (no baseline record
files, no growth record files) is judged in the database
form, and a side whose populations stand is judged in the
records form above, whole, so every pre-cutover base
reads as it read. In the database form the tree-side judgements move
to the renders and the change's shape:

- a baseline render deleted fails, as a baseline deleted
  failed in the records form — the render is the
  baseline's standing tree form;
- render grammar: each fold parses as a baseline, and
  every ledger record parses as a record;
- render form: each render's text is the canonical
  materialization of its own content (the folds in the
  materialized text form, the ledger in the render's
  one-record-per-line form) — a hand-edited or stale
  render is named from the tree alone;
- the ledger stands: a database-form tree carries it as
  the database's render, and its absence fails;
- between database-form sides a render may move only in
  render form; and record files standing over a
  database-form base are refused in plain words — the
  populations' home is the database, and a claim banks
  as a row through the record acts, not as a file.

The cutover itself — a records-form base, a database-form
head — is judged as its own shape: the folds stand as
they stood, byte-equal (the crossing moves no entry), and
the head ledger is the byte-exact render of the union of
the base's growth records, the unassembled claims carried
as the database carries them — no record lost in the
deletion. Any other records-to-database shape is refused
in plain words: the crossing is one act with this shape.

What the database form moves off the tree is named, not
dropped: the hand-carried adjudication in its database
form — a record standing in a render with no row carrying
it in baselines_depthdriver, and a row no render carries —
and the chaining and assembly over rows are judged where
the rows stand, in the weekly consolidation act's
seat-side course, where the database is reachable (the
weekly act reads the fold from the views clean); the
pawl's database-form pass line names that home on every
pass. The writers of rows are GameRight's repointed
record acts (GameRight PR #2980); this pawl never was one.

Judged: design/file-cap-baseline.json and
design/docs-baseline.json and their records (dupe records
are not size entries). An unreadable or deleted baseline
fails in plain words.

Run by tools/check_pr.py; by hand:
`python tools/baseline_pawl.py [--base REF]`, or the landed
read: `python tools/baseline_pawl.py --landed
[--allow-unrendered]`.
"""
from __future__ import annotations

import argparse
import hashlib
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
RECORDS_ROOT = "state/baseline-records"
RECORD_KINDS = ("bank", "raise", "shrink", "restate", "remove", "resolve")
DECISION_KINDS = ("bank", "raise", "shrink", "restate", "remove")
KEY_NAMES = ("path", "dupe", "component")
ISSUE = re.compile(r"^#\d+$")


def records_dir_rel(rel: str) -> str:
    """The records directory a baseline's decisions stand
    in, tree-relative: the baseline's filename without its
    suffix, under the records root (GameRight's
    records_dir_rel, restated)."""
    name = Path(rel).name
    if name.endswith(".json"):
        name = name[: -len(".json")]
    return f"{RECORDS_ROOT}/{name}"


def parse_baseline(text: str | None, rel: str) -> tuple[dict[str, int] | None, str]:
    """({path: bytes} | None, problem): None means the file
    does not stand. Dupe records are skipped; anything else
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


def _growth_claim_problem(record: dict) -> str:
    """Why a growth claim — a growth record carrying no
    "from", the branch form (issue #2935) — cannot stand, or
    "" if it can: the decision complete (baseline, path, to,
    reason, issue), the chaining the landing assembly's."""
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


# --- the baseline records: grammar, digest, fold -----------------

def record_digest(record: dict) -> str:
    """A baseline record's identity: the sha256 of its
    canonical form (GameRight's record_digest, restated) —
    one decision carries one digest however it is formatted
    on disk."""
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def is_claim(record: dict) -> bool:
    """Whether a baseline record stands in the claim form:
    the decision with no "after" (GameRight's is_claim,
    restated)."""
    return "after" not in record


def baseline_record_problem(record: dict, source: str, rel: str) -> str:
    """Why a baseline record cannot stand, or "" — the
    records grammar (GameRight's _record_problem, restated):
    the baseline named is the baseline whose records these
    are; the kind is a record kind; the key names exactly
    one of path/dupe/component; "after", when it stands, is
    a list of digests; a claim carries a decision kind,
    never "resolve"; the entry is the standing form after
    the decision, null only for a remove."""
    if not isinstance(record, dict):
        return f"{source}: a baseline record must be a JSON object"
    if record.get("baseline") != rel:
        return (f"{source}: a baseline record's \"baseline\" must name "
                f"the baseline whose records it stands among ({rel})")
    if record.get("kind") not in RECORD_KINDS:
        return (f"{source}: a baseline record's \"kind\" must be one "
                f"of {', '.join(RECORD_KINDS)}")
    key = record.get("key")
    if (
        not isinstance(key, dict)
        or sum(1 for name in KEY_NAMES if name in key) != 1
        or not isinstance(next(iter(key.values())), str)
        or not next(iter(key.values()))
    ):
        return (f"{source}: a baseline record's \"key\" must name "
                "exactly one of \"path\", \"dupe\" or \"component\"")
    if "after" in record:
        after = record.get("after")
        if not isinstance(after, list) or any(
            not isinstance(item, str) for item in after
        ):
            return (f"{source}: a baseline record's \"after\" must be "
                    "a list of the digests it succeeds")
    elif record.get("kind") == "resolve":
        return (f"{source}: a \"resolve\" record is a chaining, "
                "not a decision — it succeeds the heads it "
                "resolves, so it cannot stand as a claim. A claim "
                "carries one of the decision kinds; the landing "
                "act chains it.")
    entry = record.get("entry")
    if record.get("kind") == "remove":
        if entry is not None:
            return (f"{source}: a \"remove\" record carries no "
                    "entry — the discharge is the whole record")
    elif not isinstance(entry, dict):
        return (f"{source}: a baseline record's \"entry\" must be "
                "the entry's standing form after the decision "
                "(null only for a \"remove\")")
    return ""


def _entry_key(key: dict) -> tuple[str, str]:
    for name in KEY_NAMES:
        if name in key:
            return name, key[name]
    return "", ""


def _claim_weight(key: tuple[str, str], entry: dict | None) -> int:
    """A claim's judged weight for the fold's application
    order (GameRight's _claim_weight, restated): a dupe's
    path count, a size entry's recorded bytes, an
    unreadable value below every readable one."""
    if entry is None:
        return -1
    if key[0] == "dupe":
        return len(entry.get("paths") or [])
    value = entry.get("bytes")
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


def fold_records(records: list[dict]) -> tuple[list[dict], list[dict], str]:
    """(chain payload, claimed payload, problem) — the fold
    of one baseline's records (GameRight's fold_records,
    restated for the pawl's judgements). The chain payload
    is each entry's standing form at its chain's head; the
    claimed payload applies the standing claims over it —
    the greatest claim stands, a discharge claim removes
    the entry, a discharge against a standing-form claim
    refuses as a genuine conflict. A fork (two standing
    heads), a cycle, or a record chaining from a digest
    that does not stand is a problem in plain words: the
    fold refuses, it never takes a side. Grammar is the
    caller's judgement (baseline_record_problem); the fold
    judges structure."""
    chained: dict[tuple[str, str], dict[str, dict]] = {}
    claims: dict[tuple[str, str], list[dict]] = {}
    for record in records:
        key = _entry_key(record.get("key") or {})
        if is_claim(record):
            claims.setdefault(key, []).append(record)
        else:
            chained.setdefault(key, {})[record_digest(record)] = record
    standing: dict[tuple[str, str], dict | None] = {}
    for key, chain in chained.items():
        named: set[str] = set()
        for record in chain.values():
            for parent in record.get("after") or []:
                if parent not in chain:
                    return [], [], (
                        f"the record for {key[0]} {key[1]} chains from "
                        f"a digest that does not stand in its chain — "
                        "the chain is detached; a record chains from "
                        "the standing records of its own entry")
                named.add(parent)
        heads = [d for d in chain if d not in named]
        if len(heads) != 1:
            return [], [], (
                f"the records for {key[0]} {key[1]} stand with "
                f"{len(heads)} heads — a fork: two records chain "
                "from the same standing head and neither succeeds "
                "the other. The cure is the landing derivation's "
                "resolve record chaining both heads, never a side "
                "taken whole")
        seen: set[str] = set()
        stack = [heads[0]]
        while stack:
            digest = stack.pop()
            if digest in seen:
                continue
            seen.add(digest)
            stack.extend(chain[digest].get("after") or [])
        if len(seen) != len(chain):
            return [], [], (
                f"the records for {key[0]} {key[1]} do not all "
                "chain into its head — a detached chain stands "
                "beside the head's; the fold judges whole chains")
        standing[key] = chain[heads[0]].get("entry")
    claimed = dict(standing)
    for key, key_claims in claims.items():
        standing_forms = [c for c in key_claims if c.get("entry") is not None]
        if standing_forms and len(standing_forms) != len(key_claims):
            return [], [], (
                f"the claims for {key[0]} {key[1]} cannot both "
                "stand — one discharges the entry while another "
                "carries it standing. A discharge against a "
                "standing form is a genuine conflict, a person's "
                "decision, recorded by hand")
        if not standing_forms:
            claimed[key] = None
        else:
            best = max(
                standing_forms,
                key=lambda c: (_claim_weight(key, c.get("entry")),
                               record_digest(c)),
            )
            claimed[key] = best.get("entry")
    def payload_of(forms: dict[tuple[str, str], dict | None]) -> list[dict]:
        return [forms[key] for key in sorted(forms, key=lambda k: k[1])
                if forms[key] is not None]
    return payload_of(standing), payload_of(claimed), ""


def payload_text(payload: list[dict]) -> str:
    """The canonical text of a folded baseline (GameRight's
    payload_text, restated): the whole payload rendered
    expanded — the materialized form the landing act
    writes."""
    if not payload:
        return "[]\n"
    return json.dumps(payload, indent=2) + "\n"


def _payload_maps(payload: list[dict], rel: str) -> tuple[dict[str, int], str]:
    """({path: bytes}, problem) for a folded payload — the
    pawl's size map of it (dupe records are not size
    entries; an entry that cannot be read as one is a
    problem, as in parse_baseline)."""
    entries: dict[str, int] = {}
    for index, entry in enumerate(payload):
        if isinstance(entry, dict) and "dupe" in entry:
            continue
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("path"), str)
            or not entry.get("path")
            or not isinstance(entry.get("bytes"), int)
            or isinstance(entry.get("bytes"), bool)
        ):
            return {}, f"{rel} entry {index + 1} is not a " '{"path", "bytes"} record'
        entries[entry["path"]] = entry["bytes"]
    return entries, ""


# --- reading the records surface ---------------------------------

def _parse_record_files(
    files: dict[str, str], rel: str
) -> tuple[dict[str, dict], list[str]]:
    """({filename: record}, problems) for one baseline's
    record files as raw texts: a file that does not parse,
    or a record failing the grammar, is a problem in plain
    words."""
    records: dict[str, dict] = {}
    problems: list[str] = []
    folder = records_dir_rel(rel)
    for name in sorted(files):
        try:
            record = json.loads(files[name])
        except ValueError as exc:
            problems.append(f"{folder}/{name} cannot be read as JSON: {exc}")
            continue
        if not isinstance(record, dict):
            problems.append(f"{folder}/{name}: a baseline record must "
                            "be a JSON object")
            continue
        why = baseline_record_problem(record, f"{folder}/{name}", rel)
        if why:
            problems.append(why)
            continue
        records[name] = record
    return records, problems


class Bank:
    """One baseline's standing state on one side of a read:
    its record files (name -> text), their parsed records,
    its chain and claimed payloads and size maps, and its
    JSON's text. The fold is computed from the records when
    any stand; the JSON is the payload when none do (the
    file form a tree stands in before its records stand)."""

    def __init__(self, rel: str, files: dict[str, str],
                 json_text: str | None):
        self.rel = rel
        self.files = files
        self.json_text = json_text
        self.records, self.problems = _parse_record_files(files, rel)
        self.chain_payload: list[dict] = []
        self.claimed_payload: list[dict] = []
        self.chain_map: dict[str, int] = {}
        self.claimed_map: dict[str, int] = {}
        if self.records or files:
            payload, claimed, problem = fold_records(
                list(self.records.values()))
            if problem:
                self.problems.append(f"{rel}: {problem}")
            else:
                self.chain_payload = payload
                self.claimed_payload = claimed
                self.chain_map, why = _payload_maps(payload, rel)
                if why:
                    self.problems.append(why)
                self.claimed_map, why = _payload_maps(claimed, rel)
                if why:
                    self.problems.append(why)
        else:
            payload, problem = parse_records(json_text, rel)
            if problem:
                self.problems.append(problem)
            elif payload is not None:
                self.chain_payload = payload
                self.claimed_payload = payload
                entries, why = parse_baseline(json_text, rel)
                if why:
                    self.problems.append(why)
                else:
                    self.chain_map = entries or {}
                    self.claimed_map = entries or {}

    def claims(self) -> list[dict]:
        return [r for r in self.records.values() if is_claim(r)]

    def chained(self) -> list[dict]:
        return [r for r in self.records.values() if not is_claim(r)]


def _decision(record: dict) -> tuple:
    """A record's decision, the identity a chaining carries:
    two records with the same decision are the same decision
    made twice (the claim and its chained form alike)."""
    return (record.get("baseline"), record.get("kind"),
            _canon(record.get("key") or {}), _canon(record.get("entry") or {}))


# --- the change read ----------------------------------------------

def _records_stand(banks: dict[str, Bank],
                   groups: list[list[dict]]) -> bool:
    """Whether one side of a read stands in the records
    form (issue #3230): any baseline record files stand,
    or any growth record file carries records. A side with
    neither stands in the database form — its populations'
    home is baselines_depthdriver and the tree carries the
    renders. The form is read from the tree at the read
    site (the working tree's files for a head, the ref's
    tree for a base), never configured, and handed to the
    judgements as a fact, the way the tip fact is."""
    if any(bank.files for bank in banks.values()):
        return True
    return any(groups)


def _base_records_stand(base: str) -> bool:
    """Whether the base ref's tree stands in the records
    form: any file stands under the records root or the
    growth record directory at that ref."""
    r = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", base, "--",
         RECORDS_ROOT, GROWTH_RECORD_DIR],
        cwd=REPO, capture_output=True, text=True)
    return bool(r.stdout.strip())


def _render_problems(banks: dict[str, Bank],
                     ledger: list[dict],
                     ledger_text: str | None,
                     *, side: str) -> list[str]:
    """The database form's render judgements over one side
    (issue #3230): each baseline stands as its render, in
    the render's canonical materialized form; the ledger
    stands, its records parse as records, and its text is
    the render's canonical text of its own records. A
    hand-edited or stale render is named from the tree
    alone. The renders' correspondence to the database's
    rows is not judged here — it stands in the weekly
    consolidation act's seat-side course, named on the
    pawl's pass line."""
    problems: list[str] = []
    for rel in BASELINES:
        bank = banks[rel]
        if bank.json_text is None:
            problems.append(
                f"{rel} does not stand at the {side} — in the "
                "database form the baseline stands in the tree "
                "as the database's render; its records "
                "discharge entries in baselines_depthdriver, "
                "and the render materializes what stands")
        elif not bank.problems and bank.json_text != payload_text(
                bank.chain_payload):
            problems.append(
                f"{rel}: the baseline at the {side} is not the "
                "render's canonical materialization of its "
                "content — the renders render from "
                "baselines_depthdriver (GameRight's "
                "baselines-render) in one canonical form; a "
                "hand-edited or stale render is named here, "
                "and the render's correspondence to the "
                "database's rows is the weekly consolidation "
                "act's seat-side read")
    if ledger_text is None:
        problems.append(
            f"{LEDGER} does not stand at the {side} — in the "
            "database form the tree carries the ledger as the "
            "database's render of its growth rows")
    else:
        for record in ledger:
            why = _record_problem(record)
            if why:
                problems.append(
                    f"{LEDGER}: a record standing in the ledger "
                    f"at the {side} cannot stand: {why}")
        if ledger_text != _render_text(ledger):
            problems.append(
                f"{LEDGER}: the ledger at the {side} is not the "
                "render's canonical text of its own records — "
                "the ledger renders from baselines_depthdriver "
                "in one canonical form (one record per line, "
                "the records in their standing order); a "
                "hand-edited or stale render is named here")
    return problems


def _check_database_change(base_banks: dict[str, Bank],
                           head_banks: dict[str, Bank],
                           base_ledger: list[dict],
                           head_ledger: list[dict],
                           *, base_ledger_text: str | None = None,
                           head_ledger_text: str | None = None
                           ) -> list[str]:
    """The change read between two database-form sides
    (issue #3230): the renders and the change's shape. A
    render may move only in render form — grammar and the
    canonical form judged at the head (the base is the
    standing tree, judged whole by the landed read there).
    Whether a moved render corresponds to the database's
    rows is the weekly consolidation act's adjudication,
    where the database is reachable."""
    return _render_problems(head_banks, head_ledger,
                            head_ledger_text, side="head")


def _check_cutover(base_banks: dict[str, Bank],
                   head_banks: dict[str, Bank],
                   base_groups: list[list[dict]],
                   head_ledger: list[dict],
                   *, head_ledger_text: str | None = None
                   ) -> list[str]:
    """The cutover judged as its own shape (issue #3230): a
    records-form base, a database-form head. The folds
    stand as they stood, byte-equal — the crossing moves
    no entry — and the head ledger is the byte-exact
    render of the union of the base's growth records, the
    unassembled claims carried as the database carries
    them: no record lost in the deletion. Any other
    records-to-database shape is refused here in plain
    words: the crossing is one act with this shape, and a
    different shape is judged when its own charge names
    it."""
    problems: list[str] = []
    for rel in BASELINES:
        if head_banks[rel].json_text != base_banks[rel].json_text:
            problems.append(
                f"{rel}: this change crosses the populations "
                "to the database and moves the baseline — the "
                "crossing moves no entry: the fold stands as "
                "the database's render of the chain that stood "
                "at the base, byte-equal to the fold that "
                "stood there. A move is another act, judged "
                "in its own charge; land it apart from the "
                "crossing")
    problems.extend(_render_problems(head_banks, head_ledger,
                                     head_ledger_text, side="head"))
    if problems:
        return problems
    union = _union(base_groups)
    if head_ledger != union:
        head_count = Counter(_canon(r) for r in head_ledger)
        union_count = Counter(_canon(r) for r in union)
        by_canon: dict[str, dict] = {}
        for record in union + head_ledger:
            by_canon.setdefault(_canon(record), record)
        for canon in (union_count - head_count).elements():
            problems.append(
                f"{LEDGER}: the record ({_describe(by_canon[canon])}) "
                f"stands in the base's growth records in "
                f"{GROWTH_RECORD_DIR}/ and not in the ledger this "
                "crossing carries — the crossing carries the "
                "population whole: the ledger it lands is the "
                "render of the union of the base's growth "
                "records, every record the files carried, the "
                "unassembled claims among them as the database "
                "carries them")
        for canon in (head_count - union_count).elements():
            problems.append(
                f"{LEDGER}: the record ({_describe(by_canon[canon])}) "
                "stands in the ledger this crossing carries "
                f"with no growth record at the base in "
                f"{GROWTH_RECORD_DIR}/ carrying it — the crossing "
                "renders the population that stood, whole; a "
                "record beyond it is another act's, judged in "
                "its own charge")
    return problems


def check(base_banks: dict[str, Bank], head_banks: dict[str, Bank],
          base_groups: list[list[dict]], head_groups: list[list[dict]],
          base_ledger: list[dict], head_ledger: list[dict],
          *, base_ledger_text: str | None = None,
          head_ledger_text: str | None = None,
          head_contains_base: bool = False,
          base_records_form: bool = True,
          head_records_form: bool = True) -> list[str]:
    """The pawl's verdict on one change, as problem lines
    (empty is a pass). The banks carry each baseline's two
    states; the group args are each side's growth record
    files' record lists, in name order; the ledger texts are
    the two sides' ledger files as written (None: that
    side's file does not stand, or the caller reads records
    only). The form args carry each side's form as read
    from its tree at the read site (issue #3230)."""
    problems: list[str] = []
    for rel in BASELINES:
        problems.extend(f"at the base: {p}"
                        for p in base_banks[rel].problems)
        problems.extend(head_banks[rel].problems)
        if base_banks[rel].json_text is not None \
                and head_banks[rel].json_text is None:
            problems.append(
                f"{rel} does not stand in this change — a baseline "
                "is not deleted; its records discharge entries, "
                "and what stands is materialized — the fold of "
                "its records in the records form, the database's "
                "render in the database form (issue #3230)")
    if problems:
        return problems
    # The form each side stands in (issue #3230), handed in
    # as read from its tree: the records form where its
    # populations stand, the database form where they have
    # crossed. Two records sides judge as they always
    # judged; the cutover and the database form judge in
    # their own shapes below; record files standing over a
    # database-form base are the retired form returning,
    # refused as a shape.
    if not base_records_form and not head_records_form:
        return _check_database_change(
            base_banks, head_banks, base_ledger, head_ledger,
            base_ledger_text=base_ledger_text,
            head_ledger_text=head_ledger_text)
    if base_records_form and not head_records_form:
        return _check_cutover(
            base_banks, head_banks, base_groups, head_ledger,
            head_ledger_text=head_ledger_text)
    if not base_records_form and head_records_form:
        return [
            "the record populations stand in this change over "
            "a base whose populations have crossed to "
            "baselines_depthdriver — the file form retired at "
            "the cutover (issue #3230): a baseline record or a "
            f"growth record stands as a row in the database, "
            "banked by the record acts under the change's "
            "context, and the tree carries the renders. Land "
            "no record files; the pawl judges the renders and "
            "the change's shape"]
    base_records = _union(base_groups)
    head_records = _union(head_groups)
    by_canon = {}
    for record in base_records + head_records:
        by_canon.setdefault(_canon(record), record)
    base_count = Counter(_canon(r) for r in base_records)
    head_count = Counter(_canon(r) for r in head_records)
    base_ledger_canons = {_canon(r) for r in base_ledger}

    # The change's shape: a landing moves the fold (a JSON
    # differs), chains records, or completes a growth claim
    # that stood at the base. Anything else is a branch
    # change and is judged in the branch form.
    landing = False
    for rel in BASELINES:
        base_bank, head_bank = base_banks[rel], head_banks[rel]
        if base_bank.json_text != head_bank.json_text:
            landing = True
        base_names = set(base_bank.files)
        for name in head_bank.files:
            record = head_bank.records.get(name)
            if name not in base_names and record is not None \
                    and not is_claim(record):
                landing = True
    base_claim_canons = {
        _canon(r) for r in base_records if "from" not in r}
    for canon in (head_count - base_count).elements():
        record = by_canon[canon]
        if "from" in record and _growth_claim_key(record) in {
                _growth_claim_key(by_canon[c]) for c in base_claim_canons}:
            landing = True

    # The tip fact (issue #3095, slice 1): a head containing
    # the base ref's tip is judged as a landing head, so a
    # change that moves the pawl's surface there stands in
    # the landing form whatever its shape — its claims judged
    # chained and assembled by the landing form's own
    # recomputation, which names the compositions owed. A
    # change that moves nothing in the surface is judged
    # exactly as before, and the ledger-only change keeps its
    # standing judgment below: the render is a composition,
    # not a claims head.
    surface_moved = any(
        base_banks[rel].files != head_banks[rel].files
        or base_banks[rel].json_text != head_banks[rel].json_text
        for rel in BASELINES
    ) or head_records != base_records
    if head_contains_base and surface_moved:
        landing = True

    if not landing:
        problems.extend(_check_branch(base_banks, head_banks,
                                      base_records, head_records,
                                      base_count, head_count, by_canon,
                                      base_ledger_canons))
    else:
        problems.extend(_check_landing(base_banks, head_banks,
                                       base_records, head_records,
                                       base_count, head_count, by_canon,
                                       base_ledger_canons))
    # The ledger: it renders at landing from the growth
    # records, so a change carries it only as the render
    # (issue #2256) — judged exactly, as before — or in a
    # landing, as the render of the head's growth records.
    if head_ledger_text is not None or base_ledger_text is not None:
        differs = head_ledger_text != base_ledger_text
    else:
        differs = head_ledger != base_ledger
    if differs:
        surface_still = all(
            base_banks[rel].files == head_banks[rel].files
            and base_banks[rel].json_text == head_banks[rel].json_text
            for rel in BASELINES
        ) and head_records == base_records
        if surface_still and head_ledger_text is not None:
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
        elif landing and head_ledger_text is not None:
            if head_ledger_text != _render_text(head_records):
                tail = (
                    ": at the tip the render is the landing's own "
                    "output, carried in the change — no standing "
                    "form carries it past the merge"
                    if head_contains_base else
                    ", or leaves it standing for the render "
                    "step's own pull request")
                problems.append(
                    f"{LEDGER}: the ledger this landing carries is "
                    "not the exact render of the growth records "
                    f"standing at the head in {GROWTH_RECORD_DIR}/ — "
                    "a landing that moves the ledger renders it "
                    "(`python tools/baseline_growth.py --write` on "
                    f"the landed tree){tail}")
        else:
            problems.append(
                f"{LEDGER}: the ledger in this change differs from the "
                "ledger at the base — a change does not carry the "
                "ledger: it renders on main from the landed "
                "growth records, so neither a record carried in it nor "
                "a render of the change's own growth records is "
                f"adjudicated here. Carry the records as growth records "
                f"in {GROWTH_RECORD_DIR}/ and leave the ledger as it stood "
                "at the base. The ledger a pull request may "
                "carry is the render itself (issue #2256) or a "
                "landing's render of its head's records")
    elif head_contains_base and landing and head_records != base_records:
        # The tip's ledger rule (issue #3095, slice 1): a
        # landing head that moves growth records carries the
        # ledger as the render of the head's records. The
        # leave-it-standing the off-tip form permits would
        # strand the render past the merge — the successor
        # shape the settled form retires.
        rendered = (
            head_ledger_text == _render_text(head_records)
            if head_ledger_text is not None
            else head_ledger == head_records)
        if not rendered:
            problems.append(
                f"{LEDGER}: this change stands at its landing "
                "head — its head contains the base ref's tip — "
                "and moves growth records, so the ledger it "
                "lands is the render of the head's growth "
                "records: the ledger stands unrendered at the "
                "tip, a landing not performed. Render it "
                "(`python tools/baseline_growth.py --write` on "
                "the landing head's tree) and carry the render "
                "in the change: the render is the machinery's "
                "output, verified here by recomputation")
    return problems


def _growth_claim_key(record: dict) -> tuple:
    """A growth record's decision apart from its chaining:
    the fields a claim carries and an assembled record
    completes — two records with the same key are the same
    decision, claimed and assembled."""
    return (record.get("baseline"), record.get("path"),
            record.get("to"), record.get("reason"), record.get("issue"))


def _check_branch(base_banks, head_banks, base_records, head_records,
                  base_count, head_count, by_canon,
                  base_ledger_canons) -> list[str]:
    """The branch form: claims only, append-only, the fold
    uncarried."""
    problems: list[str] = []
    for rel in BASELINES:
        base_bank, head_bank = base_banks[rel], head_banks[rel]
        folder = records_dir_rel(rel)
        for name in sorted(set(base_bank.files) - set(head_bank.files)):
            problems.append(
                f"{folder}: the record file {name} stood at the "
                "base and was removed — records are append-only "
                "in a branch; a claim is consumed only by the "
                "landing act that chains it")
        for name in sorted(set(base_bank.files) & set(head_bank.files)):
            if base_bank.files[name] != head_bank.files[name]:
                problems.append(
                    f"{folder}: the record file {name} was edited "
                    "in this change — a record's identity is its "
                    "digest; land a further record instead")
        for name in sorted(set(head_bank.files) - set(base_bank.files)):
            record = head_bank.records[name]
            if not is_claim(record):
                problems.append(
                    f"{folder}: the record {name} stands chained "
                    "(it carries \"after\") in a branch change — "
                    "chaining is the landing act's: a branch "
                    "writes claims, the decision with no \"after\", "
                    "and the landing store chains them in "
                    "landing order. Write the claim instead")
    # Growth records: append-only as they stood, and what a
    # branch adds stands as claims.
    for canon in (base_count - head_count).elements():
        problems.append(
            f"{GROWTH_RECORD_DIR}: the record ({_describe(by_canon[canon])}) stood "
            "at the base and was edited or removed — growth records are "
            "append-only; land a correction as a new record")
    claims_added: list[dict] = []
    for canon in (head_count - base_count).elements():
        record = by_canon[canon]
        if canon in base_ledger_canons:
            continue  # history carried into growth records, verbatim
        if "from" in record:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the record ({_describe(record)}) "
                "carries its from in a branch change — the "
                "hand-chained form: a branch writes the claim "
                "(baseline, path, to, reason, issue, with no "
                "from), and the landing assembly assigns the "
                "from from the entry's value in the landing "
                "base's chain. Write the claim instead")
            continue
        why = _growth_claim_problem(record)
        if why:
            problems.append(
                f"{GROWTH_RECORD_DIR}: a claim added by this change "
                f"cannot stand: {why}")
            continue
        claims_added.append(record)
    # The claims a branch adds for one entry are judged as
    # the assembly will stage them: in ascending-"to" order
    # they rise from where the entry's chain stands at the
    # base to the entry's claimed form in this change — a
    # merge-up that moves an entry again stages a further
    # claim over the earlier one, never edits it.
    staged_claims: dict[tuple[str, str], list[dict]] = {}
    for record in claims_added:
        staged_claims.setdefault((record["baseline"], record["path"]),
                                 []).append(record)
    for (rel, path), group in sorted(staged_claims.items()):
        standing = base_banks[rel].chain_map.get(path)
        claimed = head_banks[rel].claimed_map.get(path)
        if claimed is None:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the claim ({_describe(group[0])}) "
                f"names no entry standing in {rel} — "
                "not in its chain at the base, and no claim in this "
                "change carries the entry. A claim lands with its "
                "move, never beside it")
            continue
        group.sort(key=lambda r: r["to"])
        if standing is not None and group[0]["to"] <= standing:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the claim ({_describe(group[0])}) "
                f"names no upward move — {path} stands "
                f"at {standing} bytes in {rel}'s "
                "chain at the base, and the claim carries it to "
                f"{group[0]['to']}. A claim lands with its move, "
                "never beside it")
        elif any(b["to"] <= a["to"] for a, b in zip(group, group[1:])):
            problems.append(
                f"{GROWTH_RECORD_DIR}: the claims added for {path} in "
                f"{rel} do not rise in stages — two claims carry the "
                "entry to the same or a lower count, so the assembly "
                "cannot stage them in ascending order")
        elif group[-1]["to"] != claimed:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the claims added for {path} "
                f"carry it to {group[-1]['to']}, but "
                f"{rel}'s claimed form in this change "
                f"stands at {claimed} — the claims must cover the "
                "move the baseline actually makes")
    return problems


def _check_landing(base_banks, head_banks, base_records, head_records,
                   base_count, head_count, by_canon,
                   base_ledger_canons) -> list[str]:
    """The landing form: the act judged whole — claims
    chained, folds materialized, growth records assembled
    and chaining across the act's moves."""
    problems: list[str] = []
    for rel in BASELINES:
        base_bank, head_bank = base_banks[rel], head_banks[rel]
        folder = records_dir_rel(rel)
        # Chained records standing at the base stand at the
        # head, byte-identical: the chain is history.
        base_chained = {n for n, r in base_bank.records.items()
                        if not is_claim(r)}
        for name in sorted(base_chained - set(head_bank.files)):
            problems.append(
                f"{folder}: the chained record {name} stood at "
                "the base and was removed by this landing — "
                "the chain is append-only at a landing too; "
                "its records are the history the fold reads")
        for name in sorted(base_chained & set(head_bank.files)):
            if base_bank.files[name] != head_bank.files[name]:
                problems.append(
                    f"{folder}: the chained record {name} was "
                    "edited by this landing — a record's "
                    "identity is its digest; the chaining adds "
                    "records, it never rewrites them")
        # Every claim at the base is chained by a record
        # carrying its decision; no claim stands at the head.
        head_decisions = {_decision(r) for r in head_bank.chained()}
        for record in base_bank.claims():
            if _decision(record) not in head_decisions:
                problems.append(
                    f"{folder}: the claim for "
                    f"{_entry_key(record['key'])[1]} stood at the "
                    "base and no chained record in this landing "
                    "carries its decision — the landing act "
                    "chains every standing claim, in landing "
                    "order, from its entry's standing head")
        for record in head_bank.claims():
            problems.append(
                f"{folder}: the claim for "
                f"{_entry_key(record['key'])[1]} stands "
                "unchained at the head of a landing — the "
                "landing act chains the claims it lands; a "
                "claim still standing is a landing not "
                "performed. Run the landing store "
                "(`gameright prove baselines --save "
                "--landing-with <the merged ref>) over the "
                "merged tree")
        # The JSON is the fold's materialized text.
        if head_bank.records and head_bank.json_text is None:
            problems.append(
                f"{rel}: the baseline file does not stand in this "
                "landing while its records do — the landing store "
                "materializes the fold in the act that chains it")
        elif head_bank.records:
            if head_bank.json_text != payload_text(head_bank.chain_payload):
                problems.append(
                    f"{rel}: the baseline this landing carries "
                    "is not the fold of its records — the "
                    "landing store materializes the fold in "
                    "the act that chains it (the records are "
                    "the write; the file is their projection). "
                    "Materialize it from the head's records "
                    "and carry nothing else of the baseline")
    # Growth records: standing records append-only (a claim
    # at the base may stand completed — the same decision
    # with its from assigned); what the act adds is
    # assembled, and the act's records chain across its
    # moves.
    head_keys = {_growth_claim_key(r) for r in head_records}
    for canon in (base_count - head_count).elements():
        record = by_canon[canon]
        if "from" not in record and _growth_claim_key(record) in head_keys:
            continue  # the claim stands completed by this landing
        problems.append(
            f"{GROWTH_RECORD_DIR}: the record ({_describe(record)}) stood "
            "at the base and was edited or removed — growth records are "
            "append-only; land a correction as a new record")
    added: list[dict] = []
    for canon in (head_count - base_count).elements():
        record = by_canon[canon]
        if canon in base_ledger_canons:
            continue  # history carried into growth records, verbatim
        if "from" not in record:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the claim ({_describe(record)}) "
                "stands unassembled at the head of a landing — "
                "the landing assembly assigns its from from "
                "the entry's value in the landing base's "
                "chain (`python tools/baseline_growth.py "
                "--assemble --base <the landing base>`)")
            continue
        why = _record_problem(record)
        if why:
            problems.append(
                f"{GROWTH_RECORD_DIR}: a record added by this landing "
                f"cannot stand: {why}")
            continue
        added.append(record)
    for canon in (base_count & head_count).elements():
        record = by_canon[canon]
        if "from" not in record:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the claim ({_describe(record)}) "
                "stands unassembled at the head of a landing — "
                "the landing assembly assigns its from from "
                "the entry's value in the landing base's "
                "chain (`python tools/baseline_growth.py "
                "--assemble --base <the landing base>`)")
    # Coverage: the records the act added for one entry
    # chain byte-exact from the entry's value in the base's
    # chain to its value in the head's chain — a move banked
    # in stages is covered by its stages.
    moves: dict[tuple[str, str], tuple[int | None, int]] = {}
    for rel in BASELINES:
        before = base_banks[rel].chain_map
        after = head_banks[rel].chain_map
        for path, to in after.items():
            frm = before.get(path)
            if frm is None or to > frm:
                moves[(rel, path)] = (frm, to)
    staged: dict[tuple[str, str], list[dict]] = {}
    for record in added:
        staged.setdefault((record["baseline"], record["path"]),
                          []).append(record)
    for key, records in sorted(staged.items()):
        if key not in moves:
            for record in records:
                problems.append(
                    f"{GROWTH_RECORD_DIR}: the record ({_describe(record)}) "
                    "names no upward move in this landing's "
                    "chains — records land with their move, "
                    "never ahead of it")
            continue
        frm, to = moves[key]
        records.sort(key=lambda r: (r["to"], _canon(r)))
        cursor = frm
        chained = True
        for record in records:
            if record["from"] != cursor:
                chained = False
                break
            cursor = record["to"]
        if not chained or cursor != to:
            problems.append(
                f"{GROWTH_RECORD_DIR}: the records added for "
                f"{key[1]} in {key[0]} do not chain across this "
                f"landing's move ({frm} -> {to}) — the assembly "
                "assigns each record's from from where the "
                "chain stands, in landing order, so the "
                "records chain byte-exact from the base's "
                "value to the head's")
        else:
            del moves[key]
    for (rel, path), (frm, to) in sorted(moves.items()):
        if frm is None:
            problems.append(
                f"{rel}: {path} is a new entry in this "
                f"landing's chain at {to} bytes with no record "
                f"in {GROWTH_RECORD_DIR}/ — a new entry is an upward "
                "move; the landing assembly records it (path, "
                "from, to, reason, issue) from the claim that "
                "carried it")
        else:
            problems.append(
                f"{rel}: {path} rose {frm} -> {to} bytes in "
                f"this landing's chain with no record in "
                f"{GROWTH_RECORD_DIR}/ — the landing assembly "
                "records the move from the claim that carried "
                "it; a move without its record is the defect "
                "this pawl stands against")
    problems.extend(_check_recomputation(base_banks, head_banks, added))
    return problems


def _chain_head(bank: Bank, key: tuple[str, str]) -> dict | None:
    """The record standing at the head of one entry's chain
    in a bank — the chained record no other record of the
    entry succeeds — or None where the entry carries no
    chain. A bank whose fold stands whole carries exactly
    one head per chained entry."""
    chain = {record_digest(r): r for r in bank.chained()
             if _entry_key(r.get("key") or {}) == key}
    if not chain:
        return None
    named = {parent for r in chain.values()
             for parent in r.get("after") or []}
    sinks = [r for d, r in chain.items() if d not in named]
    if len(sinks) != 1:
        return None
    return sinks[0]


def _check_records_form(base_banks, head_banks) -> list[str]:
    """The records half of the landing-head judgment
    (issue #3069): the change's added chained records
    judged as the chain they stand in. Per entry, the
    added records must form a single-after chain from the
    entry's standing head at the base, in the order they
    stand; a "resolve" record, or one chaining from more
    than one head, is a composition, not a chaining, and
    refuses as it did under the recomputation — the
    chaining writes none, so the fork cure re-forms.
    Over the chain's end stands the history guard: the
    final added record for an entry carries the base head
    entry's raises steps whole, in order, as a prefix of
    its own — a landing appends an entry's history; it
    never drops or reorders the landed steps at the
    chain's head. What the judgment no longer refuses is
    a chain in the branch's own save order: the
    recomputation's canonical re-chaining (issue #3053's
    form) refused the store's own sediment whenever
    crossing landings moved an entry a long-lived branch
    also moved — PR #3061's head, the specimen on issue
    #3069."""
    problems: list[str] = []
    for rel in BASELINES:
        base_bank, head_bank = base_banks[rel], head_banks[rel]
        folder = records_dir_rel(rel)
        base_decisions = {_decision(r) for r in base_bank.chained()}
        added_records = [r for r in head_bank.chained()
                         if _decision(r) not in base_decisions]
        by_key: dict[tuple[str, str], list[dict]] = {}
        for record in added_records:
            if record.get("kind") == "resolve" \
                    or len(record.get("after") or []) > 1:
                # A composition, not a chaining: the landing
                # store's chaining writes one "after" per
                # record and never a "resolve" — that record
                # is the derivation's cure over a forked
                # chain, a different act from the chaining.
                problems.append(
                    f"{folder}: {_record_name(record)} stands in "
                    "this landing but no chaining produces such "
                    "a record — the landing store's chaining "
                    "writes no \"resolve\" and chains each record "
                    "from one standing head; a resolve is a "
                    "composition over a forked chain, not a "
                    "chaining output. The fork cure re-forms: "
                    "re-state the claim so the machinery chains "
                    "it, or the decision goes to a weighing")
                continue
            by_key.setdefault(_entry_key(record.get("key") or {}),
                              []).append(record)
        for key in sorted(by_key):
            head_record = _chain_head(base_bank, key)
            cursor = record_digest(head_record) \
                if head_record is not None else None
            remaining = list(by_key[key])
            final: dict | None = None
            while remaining:
                want = [cursor] if cursor else []
                nxt = [r for r in remaining
                       if (r.get("after") or []) == want]
                if len(nxt) != 1:
                    break
                final = nxt[0]
                remaining.remove(final)
                cursor = record_digest(final)
            if remaining:
                record = min(remaining, key=record_digest)
                problems.append(
                    f"{folder}: {_record_name(record)} stands in "
                    f"this landing but does not chain from where "
                    f"this landing's chain for {key[1]} stands — "
                    "the records are judged as the chain they "
                    "stand in: the first record a landing adds "
                    "for an entry chains from the entry's "
                    "standing head at the base, and each next "
                    "from the record before it; a record chained "
                    "from anywhere else is not the chain's "
                    "continuation. Re-chain the landing over "
                    "the merged tree (`gameright prove "
                    "baselines --save --landing-with <the "
                    "merged ref>)")
                continue
            if final is None or head_record is None:
                continue
            base_entry = head_record.get("entry")
            final_entry = final.get("entry")
            if not isinstance(base_entry, dict) \
                    or not isinstance(final_entry, dict):
                continue
            base_steps = base_entry.get("raises")
            if not isinstance(base_steps, list) or not base_steps:
                continue
            final_steps = final_entry.get("raises")
            if not isinstance(final_steps, list) \
                    or final_steps[:len(base_steps)] != base_steps:
                problems.append(
                    f"{folder}: {_record_name(final)} closes "
                    f"this landing's chain for {key[1]} but its "
                    "entry does not carry the entry's landed "
                    f"history whole — the entry at the base's "
                    f"head carries {len(base_steps)} raises "
                    "steps, and the closing record's entry must "
                    "carry those steps whole, in order, as its "
                    "first steps: raises steps are appended "
                    "across a landing, never dropped or "
                    "reordered at the chain's head. Compose "
                    "the entry over the landed history and "
                    "append the landing's steps after it")
    return problems


def _record_name(record: dict) -> str:
    """A baseline record named for a problem line: its kind
    and its entry's key name."""
    key = record.get("key") or {}
    name = next((key[n] for n in KEY_NAMES if n in key), "?")
    return f"the {record.get('kind')} record for {name}"


def _check_recomputation(base_banks, head_banks,
                         added: list[dict]) -> list[str]:
    """The landing-head judgment (issue #3053, re-formed
    by issue #3069): the growth assembly recomputed
    outright, and the records chain judged in the
    machinery's form. The change's added growth records
    are recomputed from the claims the act completed —
    each claim's "from" the entry's value in the base's
    chain, staged per entry in ascending-"to" order —
    and the head's assembly claimed as that
    recomputation. The records are not re-serialized:
    the store's successive saves write a branch's records
    in history order, which no canonical re-chaining of
    them reproduces, so the verdict judges the added
    records as the chain they stand in (the records
    half, _check_records_form). The folds'
    materialization and the ledger's render are the
    act's remaining outputs, judged by the standing
    lines (the JSON the fold's exact text; the ledger
    the render of the head's growth records)."""
    problems: list[str] = _check_records_form(base_banks, head_banks)
    # The growth assembly, recomputed: each claim the act
    # completed (the assembled records it added), staged
    # per entry in ascending-"to" order, its "from" the
    # entry's value in the base's chain, then the last
    # stage's "to". A claim naming no upward move from
    # where its chain stands refuses the assembly whole —
    # the coverage lines above carry that refusal, so the
    # recomputation stands down for the growth surface
    # there.
    staged_claims: dict[tuple[str, str], list[dict]] = {}
    for record in added:
        claim = {name: record[name] for name in
                 ("baseline", "path", "to", "reason", "issue")}
        staged_claims.setdefault((record["baseline"], record["path"]),
                                 []).append(claim)
    expected: list[dict] = []
    refused = False
    for (rel, path), group in sorted(staged_claims.items()):
        standing = base_banks[rel].chain_map.get(path)
        # The assembly reads size entries only (a baseline
        # whose entries carry no byte size stands outside
        # the growth surface; its chain value is no cursor).
        cursor = standing if isinstance(standing, int) else None
        for claim in sorted(group, key=lambda r: r["to"]):
            if cursor is not None and claim["to"] <= cursor:
                refused = True
                break
            expected.append({"baseline": rel, "path": path,
                             "from": cursor, "to": claim["to"],
                             "reason": claim["reason"],
                             "issue": claim["issue"]})
            cursor = claim["to"]
        if refused:
            break
    if not refused:
        expected_count = Counter(_canon(r) for r in expected)
        actual_count = Counter(_canon(r) for r in added)
        by_canon = {}
        for record in expected + added:
            by_canon.setdefault(_canon(record), record)
        for canon in (actual_count - expected_count).elements():
            record = by_canon[canon]
            problems.append(
                f"{GROWTH_RECORD_DIR}: the assembled record "
                f"({_describe(record)}) is not the landing "
                "assembly's output — the assembly assigns "
                "each claim's from from the entry's value in "
                "the landing base's chain, staging claims on "
                "one entry in ascending-to order; a record "
                "the recomputation does not produce was "
                "chained by hand. Write the claim (baseline, "
                "path, to, reason, issue, with no from) and "
                "let the assembly complete it (`python "
                "tools/baseline_growth.py --assemble --base "
                "<the landing base>`)")
        for canon in (expected_count - actual_count).elements():
            record = by_canon[canon]
            problems.append(
                f"{GROWTH_RECORD_DIR}: the assembly completes "
                f"the claim ({_describe(record)}) and no such "
                "record stands at the head of this landing — "
                "the landing act has not assembled it in the "
                "machinery's form (`python "
                "tools/baseline_growth.py --assemble --base "
                "<the landing base>`)")
    return problems


def check_landed(head_groups: list[list[dict]], head_ledger: list[dict],
                 *, allow_unrendered: bool = False,
                 head_banks: dict[str, Bank] | None = None,
                 lag: list[str] | None = None,
                 head_ledger_text: str | None = None,
                 records_form: bool = True) -> list[str]:
    """The landed read (issue #2187): the tree as it stands,
    no base — the ledger against the render of its own
    growth records, whole; the baselines' folds whole, their
    JSONs their folds' materialized text; and no claim
    standing unchained or unassembled. A record standing in
    the ledger that no growth record carries is hand-carried
    and named; a record the growth records carry that the
    ledger lacks is unrendered — the render step's own work,
    permitted only under allow_unrendered (the render step's
    pre-render read, where the render that follows cures it
    and the post-landing read judges whole); claims standing
    and growth claims unassembled are the landing act's lag
    in the same form — named always, permitted only under
    allow_unrendered. A ledger holding the render's records
    in another order is named as such. Empty is a pass.

    In the database form (issue #3230 — no record
    population stands) the read judges the renders: each
    baseline stands, in the render's canonical form; the
    ledger stands, its records parse, its text the
    render's canonical text. The renders' correspondence
    to baselines_depthdriver's rows — the hand-carried
    adjudication in its database form — is the weekly
    consolidation act's seat-side read, named on the
    pawl's pass line, not judged from the tree."""
    if head_banks is not None and not records_form:
        return _render_problems(head_banks, head_ledger,
                                head_ledger_text, side="landed tree")
    problems: list[str] = []
    if lag is None:
        lag = []
    if head_banks is not None:
        for rel in BASELINES:
            bank = head_banks[rel]
            problems.extend(bank.problems)
            claims = bank.claims()
            if claims:
                line = (f"{records_dir_rel(rel)}: {len(claims)} claim(s) "
                        "stand unchained in the landed tree — the "
                        "landing act has not chained them")
                (lag if allow_unrendered else problems).append(line)
            if bank.records and bank.json_text is None:
                problems.append(
                    f"{rel}: the baseline file does not stand while "
                    "its records do — the landing store materializes "
                    "the fold in the act that chains it")
            elif bank.records:
                if bank.json_text != payload_text(bank.chain_payload):
                    problems.append(
                        f"{rel}: the baseline standing in the tree "
                        "is not the fold of its records — the "
                        "landing store materializes the fold in "
                        "the act that chains it; a stale "
                        "materialization is a landing not "
                        "performed")
    rendered = _union(head_groups)
    for record in rendered:
        if "from" not in record:
            line = (f"{GROWTH_RECORD_DIR}: the claim ({_describe(record)}) "
                    "stands unassembled in the landed tree — the "
                    "landing assembly has not assigned its from")
            (lag if allow_unrendered else problems).append(line)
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


def _show_many(base: str, rels: list[str]) -> dict[str, str]:
    """{rel: text} for many files at one ref, read through a
    single `git cat-file --batch` — the records surface stands
    in thousands of small files, and a git call per file made
    the base read minutes of process spawns. A file that does
    not stand at the ref, or is not UTF-8, is absent from the
    result."""
    if not rels:
        return {}
    proc = subprocess.Popen(["git", "cat-file", "--batch"], cwd=REPO,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    out: dict[str, str] = {}
    try:
        for rel in rels:
            proc.stdin.write(f"{base}:{rel}\n".encode())
            proc.stdin.flush()
            parts = proc.stdout.readline().decode().split()
            if len(parts) < 3 or parts[1] == "missing":
                continue
            data = proc.stdout.read(int(parts[2]))
            proc.stdout.read(1)  # the batch's trailing newline
            try:
                out[rel] = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
    finally:
        proc.stdin.close()
        proc.wait()
    return out


def _base_groups(base: str) -> tuple[list[list[dict]], list[str]]:
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", base, "--", GROWTH_RECORD_DIR],
                       cwd=REPO, capture_output=True, text=True)
    rels = [rel for rel in sorted(r.stdout.splitlines())
            if rel.endswith(".json")]
    texts = _show_many(base, rels)
    groups: list[list[dict]] = []
    problems: list[str] = []
    for rel in rels:
        records, problem = parse_records(texts.get(rel), rel)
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


def _base_bank(base: str, rel: str) -> Bank:
    folder = records_dir_rel(rel)
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", base, "--", folder],
                       cwd=REPO, capture_output=True, text=True)
    names = [name for name in sorted(r.stdout.splitlines())
             if name.endswith(".json")]
    texts = _show_many(base, names)
    files = {Path(name).name: texts[name] for name in names if name in texts}
    return Bank(rel, files, _show_exact(base, rel))


def _head_bank(rel: str) -> Bank:
    folder = REPO / records_dir_rel(rel)
    files: dict[str, str] = {}
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            text = _head_exact(f"{records_dir_rel(rel)}/{path.name}")
            if text is not None:
                files[path.name] = text
    return Bank(rel, files, _head_exact(rel))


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
        lag: list[str] = []
        head_groups, found = _head_groups()
        problems.extend(found)
        head_ledger, problem = parse_records(_head_text(LEDGER), LEDGER)
        if problem:
            problems.append(problem)
        head_banks = {rel: _head_bank(rel) for rel in BASELINES}
        records_form = _records_stand(head_banks, head_groups)
        problems.extend(check_landed(head_groups, head_ledger or [],
                                     allow_unrendered=args.allow_unrendered,
                                     head_banks=head_banks, lag=lag,
                                     head_ledger_text=_head_exact(LEDGER),
                                     records_form=records_form))
        for line in lag:
            print(f"baseline_pawl: permitted lag — {line}")
        if problems:
            for problem in problems:
                print(f"baseline_pawl: {problem}")
            return 1
        if not records_form:
            print("baseline_pawl: the landed tree stands in the "
                  "database form — the renders stand whole and "
                  "in render form; a record standing in a render "
                  "with no row carrying it in "
                  "baselines_depthdriver, and a row no render "
                  "carries, are judged by the weekly "
                  "consolidation act's seat-side read, where "
                  "the database is reachable (issue #3230)")
        elif args.allow_unrendered:
            print("baseline_pawl: no hand-carried record stands in "
                  "the landed ledger")
        else:
            print("baseline_pawl: the landed tree stands in the "
                  "claims form, whole — folds materialized, claims "
                  "chained, the ledger the render of its records")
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
    base_banks = {rel: _base_bank(base, rel) for rel in BASELINES}
    head_banks = {rel: _head_bank(rel) for rel in BASELINES}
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
    tip_ref = args.base if args.base is not None else "origin/main"
    r = subprocess.run(["git", "merge-base", "--is-ancestor",
                        tip_ref, "HEAD"],
                       cwd=REPO, capture_output=True, text=True)
    head_records_form = _records_stand(head_banks, head_groups)
    problems.extend(check(base_banks, head_banks, base_groups, head_groups,
                          base_ledger or [], head_ledger or [],
                          base_ledger_text=base_ledger_text,
                          head_ledger_text=head_ledger_text,
                          head_contains_base=r.returncode == 0,
                          base_records_form=_base_records_stand(base),
                          head_records_form=head_records_form))
    if problems:
        for problem in problems:
            print(f"baseline_pawl: {problem}")
        return 1
    if not head_records_form:
        print("baseline_pawl: the change stands in the database "
              "form — the renders in render form; the renders' "
              "correspondence to baselines_depthdriver is the "
              "weekly consolidation act's seat-side read "
              "(issue #3230)")
    else:
        print("baseline_pawl: no baseline move without its record, "
              "in the claims form")
    return 0


if __name__ == "__main__":
    sys.exit(main())
