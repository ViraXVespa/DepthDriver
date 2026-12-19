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

Since schema dd.smoke-specimens/2 (issue #2475) a record also carries
the specimen's *declaration*, in the enrolment's own vocabulary (the
tuning corpus's statement form, smoke/tuningcorpus.py): `decisive`,
the decisive property the chain settles for the specimen;
`settles`, the settling route — {"kind": "measure", "name": ...},
{"kind": "claims", "name": ...}, {"kind": "reads", "names": [...]},
or {"kind": "residue"}; and `material` — {"kind": "reproduced"}, or
{"kind": "drawn", "pinned_sha256": ..., "pinned_name": ...}. The
/1 form carried the answer and no declaration, and the broken test
that form let stand (action:generate@decoration/art, DD #2340) is
why the slot exists: a specimen whose decisive property no read in
the chain reaches now carries the mark in its record —
settles.kind "residue" — instead of standing silent.

The mark does mechanical work. `named` names only the pairs the
review phase may spend on: a residue record names its specimen for
the record (the programme reads it back through `residue`) and holds
its case out of review, exactly as the denomination holds a residue
specimen — not reviewed, counted in no denominator. A record that
states less than the declaration is refused at the write, on the
enrolment guard's legs: the writer is where the form is enforced,
so a broken test is caught at the door, not at the bar.

Records written in the /1 form still read: a /1 list is a specimen
list, not damage. A /1 record carries no declaration —
`declaration` returns None for it — and it names its pair exactly as
/1 read it, so a form change neither widens nor narrows the standing
meter under any seat. The declaration is a writer's obligation, not
a reader's gate: as a reader's gate it would turn every carried
record into damage and break the fail-safe's shape. `save` writes
/2 whole; records carried from a /1 file keep their fields as
carried, and every record the /2 writer writes carries the
declaration.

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

SCHEMA = "dd.smoke-specimens/2"
SCHEMAS = ("dd.smoke-specimens/1", SCHEMA)
LIST_NAME = "vl-specimens.json"
EXPECTED = ("pass", "fail")
SETTLES_KINDS = ("measure", "claims", "reads", "residue")
MATERIAL_KINDS = ("reproduced", "drawn")


def list_path(ledger_file: Path | None = None) -> Path:
    """The list's home: beside the ledger, wherever the ledger lives
    on this machine (the documented-issue map's rule)."""
    base = ledger_file if ledger_file is not None else ledger_mod.ledger_path()
    return base.parent / LIST_NAME


def load(path: Path | None = None) -> dict:
    """The list document. A missing file is an empty list — the
    meter's denominated default, not an error. A file that is not a
    specimen list raises, and the watch holds its standing meter
    until the file reads again. Documents of either standing schema
    (/1 and /2) load; a schema id this code does not know is not a
    specimen list it can read, and raises the same way."""
    path = path or list_path()
    if not path.is_file():
        return {"schema": SCHEMA, "specimens": []}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("specimens"), list):
        raise ValueError(f"{path.name}: not a specimen list (schema {SCHEMA})")
    if "schema" in doc and doc["schema"] not in SCHEMAS:
        raise ValueError(f"{path.name}: not a specimen list (schema "
                         f"{doc['schema']!r}; this code reads {SCHEMAS})")
    doc.setdefault("schema", SCHEMA)
    return doc


def save(doc: dict, path: Path | None = None) -> dict:
    """Write the list atomically in the /2 form, records sorted by
    case then fingerprint so the file's diff is the denomination's
    diff. Records carried from a /1 file keep their fields as
    carried; the document's schema is /2 from this write on."""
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


def _is_sha256(value) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(c in "0123456789abcdef" for c in value.lower())
            and value == value.lower())


def declaration_problems(decisive, settles, material) -> list[str]:
    """The problems standing in a proposed declaration, in plain
    words — the enrolment guard's legs (tuningcorpus.check_bar_set)
    applied at the list's door. An empty list is a declaration that
    may be recorded."""
    problems: list[str] = []
    if not (isinstance(decisive, str) and decisive.strip()):
        problems.append("no decisive property is named — the property "
                        "its verdict turns on is unstated")
    if not isinstance(settles, dict) or settles.get("kind") not in SETTLES_KINDS:
        problems.append("no settling route is stated — settles.kind is "
                        f"not one of {SETTLES_KINDS}")
    else:
        kind = settles["kind"]
        if kind in ("measure", "claims") and not (
                isinstance(settles.get("name"), str)
                and settles["name"].strip()):
            problems.append(f"the {kind} route names no read — the "
                            "settling read is unstated")
        elif kind == "reads" and not (
                isinstance(settles.get("names"), list)
                and settles["names"]
                and all(isinstance(n, str) and n.strip()
                        for n in settles["names"])):
            problems.append("the reads route names no reads — the "
                            "reads its pass rests on are unstated")
    if not isinstance(material, dict) or material.get("kind") not in MATERIAL_KINDS:
        problems.append("no material class is stated — material.kind "
                        f"is not one of {MATERIAL_KINDS}")
    elif material["kind"] == "drawn":
        pin = material.get("pinned_sha256")
        if pin is None:
            # A residue record's draw stands unpinned: no single
            # artifact is that specimen, and the absent pin is part
            # of the residue state the record declares. Any other
            # drawn specimen enrols only with its pin.
            if not (isinstance(settles, dict)
                    and settles.get("kind") == "residue"):
                problems.append(
                    "the specimen's material is drawn — a free sample "
                    "nothing pins — and no pinned artifact stands "
                    "with it (pinned_sha256 unstated); a drawn "
                    "specimen enrols only with the viewed artifact "
                    "itself held in the corpus's keeping")
        elif not _is_sha256(pin):
            problems.append("the pinned artifact's sha256 is not a "
                            f"sha256: {pin!r}")
    return problems


def _declaration(decisive, settles, material) -> dict:
    """The declaration as stored: the stated keys, in the enrolment
    form's shape, nothing else riding along."""
    route: dict = {"kind": settles["kind"]}
    if settles["kind"] in ("measure", "claims"):
        route["name"] = settles["name"]
    elif settles["kind"] == "reads":
        route["names"] = list(settles["names"])
    mat: dict = {"kind": material["kind"]}
    if material["kind"] == "drawn":
        if material.get("pinned_sha256") is not None:
            mat["pinned_sha256"] = material["pinned_sha256"]
        if material.get("pinned_name") is not None:
            mat["pinned_name"] = material["pinned_name"]
    return {"decisive": decisive, "settles": route, "material": mat}


def record_specimen(doc: dict, case_id: str, fingerprint: str,
                    expected: str, *, decisive: str, settles: dict,
                    material: dict, by: str | None = None,
                    at: str | None = None) -> dict:
    """Record (or replace) one specimen in a list document, with its
    declaration. Returns the record as stored. One record per (case,
    fingerprint): naming the same standing entry again replaces its
    record, so the list never carries two answers to the same
    specimen. A declaration that states less than the form is
    refused here, at the write — the enrolment guard's legs, so the
    next broken test is caught at the door, not at the bar."""
    if expected not in EXPECTED:
        raise ValueError(f"a specimen's known answer is one of {EXPECTED}, "
                         f"not {expected!r}")
    problems = declaration_problems(decisive, settles, material)
    if problems:
        raise ValueError(f"{case_id}: the declaration states less than "
                         "the form: " + "; ".join(problems))
    record = {"case": case_id, "fingerprint": fingerprint,
              "expected": expected, "by": by,
              "at": at or ledger_mod.now_iso()}
    record.update(_declaration(decisive, settles, material))
    specimens = [r for r in doc.get("specimens") or []
                 if not (r.get("case") == case_id
                         and r.get("fingerprint") == fingerprint)]
    specimens.append(record)
    doc["specimens"] = specimens
    return record


def add_specimen(case_id: str, fingerprint: str, expected: str,
                 *, decisive: str, settles: dict, material: dict,
                 by: str | None = None,
                 path: Path | None = None) -> dict:
    """The tuning programme's one call: load the list beside the
    ledger, record the specimen with its declaration, save. Returns
    the record as stored."""
    doc = load(path)
    record = record_specimen(doc, case_id, fingerprint, expected,
                             decisive=decisive, settles=settles,
                             material=material, by=by)
    save(doc, path)
    return record


def declaration(record: dict) -> dict | None:
    """A record's declaration — {decisive, settles, material} — or
    None for a record written in the /1 form, which carried none.
    The programme reads declarations back through here, never by
    reaching into the record's shape."""
    if not isinstance(record.get("settles"), dict):
        return None
    return {"decisive": record.get("decisive"),
            "settles": record.get("settles"),
            "material": record.get("material")}


def is_residue(record: dict) -> bool:
    """The unreached mark: the record declares that no read in the
    chain reaches its decisive property. A /1 record carries no
    mark and is not residue — it is the old form's record, read as
    it was written."""
    settles = record.get("settles")
    return isinstance(settles, dict) and settles.get("kind") == "residue"


def residue(doc: dict) -> list[dict]:
    """The list's residue specimens: the records carrying the
    unreached mark, standing in the corpus record outside every
    denominator. The tuning programme reads them back here."""
    return [r for r in doc.get("specimens") or [] if is_residue(r)]


def named(doc: dict) -> set[tuple[str, str]]:
    """The specimens a list names for review, as the (case,
    fingerprint) pairs review selection consults: exact on both
    halves — a record for a case's older run names that run, not
    whatever stands there now. A residue record does not name its
    pair for review: its specimen stands in the record, held out of
    the review phase the denomination holds it out of."""
    out: set[tuple[str, str]] = set()
    for record in doc.get("specimens") or []:
        if is_residue(record):
            continue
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
