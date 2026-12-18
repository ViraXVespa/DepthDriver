"""The VL specimen list: which standing runs the tuning programme has
named as specimens, so the resident watcher's review phase spends
itself on those and no others (issue #2348).

The ruling (2026-12-17, DD #2340 and DD #431): the watcher keeps
running reclassified as corpus feed, and its VL phase is *metered* to
DD #2340's denominated specimen list — the cases the tuning programme
names as specimens get their reviews; every other case's review phase
does not run. The machine checks run unmetered over the whole owed
backlog: fingerprints, geometry, telemetry are facts, and facts are
not the meter's business. The meter grows only as #2340's
denomination grows, on the record.

The list is a store of its own beside the ledger, in the
documented-issue map's style (smoke/docissues.py): `vl-specimens.json`
next to smoke.json, one JSON document with a schema id, written
atomically. A record names a specimen exactly: a case id and the
fingerprint of the standing entry that makes it a specimen — the same
pair review selection already keys on, since a case is review-owed
only when its standing entry's fingerprint is the case's own. A case
whose run re-earns under a new fingerprint is a different run, not
the specimen, and no record recorded against the old shape speaks
for it. The record also carries the corpus's known answer for the
specimen (`expected`: "pass" or "fail") — the tuning programme reads
the list back and judges reviews against it — and who recorded it,
and when.

The list's growth path is one call: when #2340's denomination names
new specimens, the staging that names them calls `add_specimen` in
the same act, so the list's new form is written by the act that
denominated it, never reconstructed later from the issue's prose.
HQ owns the list's integrity; the tuning programme's seats write it.

A missing list file is an empty list, and an empty list meters
everything: the meter fails toward not reviewing, loudly (the watch
names each held case in its log), never toward silently restoring
the unmetered drain the ruling ended. A damaged list is the
watcher's to survive the documented-issue map's way — the standing
meter holds and the damage is named — so `load` raises on a file
that is not a specimen list, and the watch catches it.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import ledger as ledger_mod

SCHEMA = "dd.smoke-specimens/1"
LIST_NAME = "vl-specimens.json"
EXPECTED = ("pass", "fail")


def list_path(ledger_file: Path | None = None) -> Path:
    """The list's home: beside the ledger, wherever the ledger lives
    on this machine (the documented-issue map's rule)."""
    base = ledger_file if ledger_file is not None else ledger_mod.ledger_path()
    return base.parent / LIST_NAME


def load(path: Path | None = None) -> dict:
    """The list document. A missing file is an empty list — the
    meter's denominated default, not an error. A file that is not a
    specimen list raises, and the watch holds its standing meter
    until the file reads again."""
    path = path or list_path()
    if not path.is_file():
        return {"schema": SCHEMA, "specimens": []}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("specimens"), list):
        raise ValueError(f"{path.name}: not a specimen list (schema {SCHEMA})")
    doc.setdefault("schema", SCHEMA)
    return doc


def save(doc: dict, path: Path | None = None) -> dict:
    """Write the list atomically, records sorted by case then
    fingerprint so the file's diff is the denomination's diff."""
    path = path or list_path()
    out = {"schema": SCHEMA,
           "specimens": sorted(doc.get("specimens") or [],
                               key=lambda r: (str(r.get("case")),
                                              str(r.get("fingerprint"))))}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    tmp.replace(path)
    return out


def record_specimen(doc: dict, case_id: str, fingerprint: str,
                    expected: str, *, by: str | None = None,
                    at: str | None = None) -> dict:
    """Record (or replace) one specimen in a list document. Returns
    the record as stored. One record per (case, fingerprint): naming
    the same standing entry again replaces its record, so the list
    never carries two answers to the same specimen."""
    if expected not in EXPECTED:
        raise ValueError(f"a specimen's known answer is one of {EXPECTED}, "
                         f"not {expected!r}")
    record = {"case": case_id, "fingerprint": fingerprint,
              "expected": expected, "by": by,
              "at": at or ledger_mod.now_iso()}
    specimens = [r for r in doc.get("specimens") or []
                 if not (r.get("case") == case_id
                         and r.get("fingerprint") == fingerprint)]
    specimens.append(record)
    doc["specimens"] = specimens
    return record


def add_specimen(case_id: str, fingerprint: str, expected: str,
                 *, by: str | None = None,
                 path: Path | None = None) -> dict:
    """The tuning programme's one call: load the list beside the
    ledger, record the specimen, save. Returns the record as
    stored."""
    doc = load(path)
    record = record_specimen(doc, case_id, fingerprint, expected, by=by)
    save(doc, path)
    return record


def named(doc: dict) -> set[tuple[str, str]]:
    """The specimens a list names, as the (case, fingerprint) pairs
    review selection consults: exact on both halves — a record for a
    case's older run names that run, not whatever stands there now."""
    out: set[tuple[str, str]] = set()
    for record in doc.get("specimens") or []:
        case = record.get("case")
        fingerprint = record.get("fingerprint")
        if isinstance(case, str) and isinstance(fingerprint, str):
            out.add((case, fingerprint))
    return out


def metered(cases: list, doc: dict) -> dict[str, str]:
    """The cases the meter holds out of the review phase: {case id:
    fingerprint} for every case whose (id, fingerprint) pair the
    list does not name. This pure form is the studio count's read;
    the watcher keeps its own stateful form (a damaged list never
    releases a case already held) over the same primitive."""
    named_pairs = named(doc)
    return {c.id: c.fingerprint for c in cases
            if (c.id, c.fingerprint) not in named_pairs}
