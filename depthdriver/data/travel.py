"""Single-subject travel: export one subject as a portable bundle and
import it into another project (issue #1016; the design is on the issue).

A bundle is a folder: `bundle.json` — an envelope (schema
`dd.subject-bundle/1`) carrying the provenance (source project, game,
subject, export stamp), the subject's record
**verbatim** in the store's own record format (`dd.subject/1`, the one
format every surface already reads — the data export's per-subject
entry is a projection of this record, so the bundle is one format at
two scopes, not a second truth), and a manifest of the travelled files
(path, size, sha256) — plus `files/` holding them byte for byte. What
travels is the whole record, facets whole (the machinery has no
partial-record shape: a selected export would arrive as facets never
written), and every file in the subject's folder.

Import is decided against the receiving store: a link whose other end
exists there by id (or is the subject itself), and a pair record whose
named type/id stands there, stay live; one whose other end is absent
is left off the record, named in
the report, and recorded on the record as a soft flag — never invented,
never silently dropped, and the bundle keeps the whole record, so a
later import where the other end exists connects it. An id that
already stands in the target refuses the import (a rename would be a
rewrite of id-keyed paths, not a copy). Files are checked before
anything is written: same bytes already there is fine, different bytes
refuses the whole import; nothing is overwritten. There is no per-item
lock flag to carry: a subject's locked material is its canon data
(locked markers, colours, style profile), travelling verbatim inside
the record, and its hard flags, travelling with it — scoped to those.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

from depthdriver.core.store import SCHEMA, Store, _write
from depthdriver.grammar import now

BUNDLE_SCHEMA = "dd.subject-bundle/1"
BUNDLE_FILE = "bundle.json"


def _folder(store: Store, type_id: str, subject_id: str) -> Path:
    return store.lay.subjects / type_id / subject_id


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def export_subject(store: Store, type_id: str, subject_id: str,
                   out: Path | None = None) -> tuple[Path, dict]:
    """Write one subject's travel bundle; returns folder and report."""
    if type_id not in store.game.types:
        raise ValueError(f"unknown type {type_id!r}")
    doc = store.load(subject_id)
    if doc["type"] != type_id:
        raise ValueError(f"{subject_id} is a {doc['type']}, not a {type_id}")
    root, folder = store.lay.subjects.parent, _folder(store, type_id, subject_id)
    out = Path(out) if out else store.lay.export / f"{subject_id}.subject"
    if out.exists() and any(out.iterdir()):
        if not (out / BUNDLE_FILE).is_file():
            raise ValueError(f"{out} already holds something that is not a subject bundle")
        if _read_bundle(out)["subject"]["id"] != subject_id:
            raise ValueError(f"{out} already holds another subject's bundle — name another --out")
        shutil.rmtree(out / "files", ignore_errors=True)
    rows, missing, outside = [], [], []
    named = [e["path"] for e in doc["refs"]["pool"]]
    if doc["refs"].get("sample"):
        named.append(doc["refs"]["sample"])
    named += [f["path"] for f in doc["refs"]["fills"] if f.get("path")]
    for name in named:
        path = root / name
        if not path.is_file():
            missing.append(name)
        elif folder not in path.parents:
            outside.append(name)
    # The approved panel and view pictures the game contract names are
    # checked the same way (issue #2531): the bundle carries the
    # subject folder's files, so one of those pictures standing only
    # in scratch — an approval recorded without its keep — would
    # otherwise travel unnamed, its name in the record and its bytes
    # nowhere. The report names it in the standing vocabulary: gone
    # under missing, standing elsewhere under outside.
    from depthdriver.core import pictures as picreg

    for entry in picreg.registry(doc).values():
        if not isinstance(entry, dict) or entry.get("state") != "approved":
            continue
        if not (entry.get("panel") or entry.get("view_for")):
            continue
        standing = picreg.picture_file(entry)
        if not standing:
            continue
        standing = str(standing)
        found = store._resolve_picture(standing)
        if found is None:
            if standing not in missing and standing not in outside:
                missing.append(standing)
        elif folder.resolve() not in found.resolve().parents:
            if standing not in missing and standing not in outside:
                outside.append(standing)
    if folder.is_dir():
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            data = path.read_bytes()
            rel = path.relative_to(root).as_posix()
            rows.append({"path": rel, "bytes": len(data), "sha256": _sha(data)})
            dest = out / "files" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    envelope = {"schema": BUNDLE_SCHEMA,
                "provenance": {"source_project": doc.get("project") or store.game.project_id,
                               "source_game": store.game.name, "source_type": type_id,
                               "source_subject_id": subject_id, "exported_at": now()},
                "subject": doc, "files": rows}
    out.mkdir(parents=True, exist_ok=True)
    _write(out / BUNDLE_FILE, envelope)
    return out, {"bundle": str(out), "subject": f"{type_id}/{subject_id}",
                 "files": len(rows), "missing": missing, "outside": outside}


def _read_bundle(bundle: Path) -> dict:
    path = Path(bundle) / BUNDLE_FILE
    if not path.is_file():
        raise ValueError(f"no bundle at {bundle} (no {BUNDLE_FILE})")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise ValueError(f"the bundle at {bundle} cannot be read") from None
    if not isinstance(doc, dict) or doc.get("schema") != BUNDLE_SCHEMA:
        raise ValueError(f"the bundle at {bundle} is not a {BUNDLE_SCHEMA} document")
    subject = doc.get("subject")
    if not isinstance(subject, dict) or subject.get("schema") != SCHEMA:
        raise ValueError("the bundle's subject is not a subject record")
    if not isinstance(doc.get("provenance"), dict) or not isinstance(doc.get("files"), list):
        raise ValueError("the bundle is missing its provenance or file manifest")
    return doc


def import_subject(store: Store, bundle: Path) -> dict:
    """Import a bundle into this store; returns its report."""
    doc = _read_bundle(bundle)
    subject, prov = doc["subject"], doc["provenance"]
    type_id, subject_id = subject["type"], subject["id"]
    if type_id not in store.game.types:
        raise ValueError(f"this game declares no type {type_id!r} — the subject cannot land here")
    if store.exists(subject_id):
        standing = store.load_raw(subject_id)
        raise ValueError(f"subject {subject_id} already stands in this game "
                         f"({standing['type']}/{standing['name']}) — import refuses "
                         "rather than merge two live subjects")
    root = store.lay.subjects.parent
    home = ("subjects", type_id, subject_id)
    landed, already, plan = [], [], []
    for row in doc["files"]:
        parts = Path(row["path"]).parts
        if parts[:3] != home or ".." in parts:
            raise ValueError(f"the bundle names a file outside the subject's folder: "
                             f"{row['path']}")
        src = Path(bundle) / "files" / row["path"]
        if not src.is_file() or _sha(src.read_bytes()) != row["sha256"]:
            raise ValueError(f"the bundle's file {row['path']} does not match its manifest")
        dest = root / row["path"]
        if dest.is_file():
            if _sha(dest.read_bytes()) == row["sha256"]:
                already.append(row["path"])
                continue
            raise ValueError(f"{row['path']} already stands in this game with different "
                             "bytes — import refuses rather than overwrite it")
        plan.append((src, dest))
        landed.append(row["path"])
    manifest = {r["path"] for r in doc["files"]}
    files_dir = Path(bundle) / "files"
    extras = sorted(rel for p in files_dir.rglob("*") if p.is_file()
                    for rel in [p.relative_to(files_dir).as_posix()] if rel not in manifest) \
        if files_dir.is_dir() else []
    arrived = copy.deepcopy(subject)
    # The bundle's revision is the home store's history, not this
    # store's: the record is new here (an id that stands refuses above),
    # so its revision starts here, as a template copy's does (issue
    # #1947).
    arrived.pop("rev", None)
    kept_links = [l for l in arrived["links"] if l["id"] == subject_id or store.exists(l["id"])]
    lost_links = [l for l in arrived["links"] if l not in kept_links]
    kept_pairs, lost_pairs = [], []
    for r in arrived["pair_records"]:
        ptype, _, pid = str(r.get("with") or "").partition("/")
        if pid and store.exists(pid) and store.load_raw(pid)["type"] == ptype:
            kept_pairs.append(r)
        else:
            lost_pairs.append(r)
    arrived["links"], arrived["pair_records"] = kept_links, kept_pairs
    stamp = now()
    flags = [{"reason": f"imported from {prov.get('source_project')} "
                        f"({prov.get('source_game')}), bundle exported {prov.get('exported_at')}",
              "source": "import", "at": stamp}]
    for link in lost_links:
        flags.append({"reason": f"the link to {link['id']} did not connect on import — "
                                f"no subject {link['id']} in this game",
                      "source": "import", "at": stamp})
    for record in lost_pairs:
        flags.append({"reason": f"the checked pair with {record.get('with')} did not "
                                f"connect on import — no such subject in this game",
                      "source": "import", "at": stamp})
    dirty = arrived.setdefault("dirty", {"hard": [], "soft": []})
    dirty["soft"] = list(dirty.get("soft") or []) + flags
    store.validate(arrived)
    for src, dest in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
    store.save(arrived)
    from depthdriver.data import refs as _refs

    families = _refs.load_families(store.game)
    known = {f["id"] for f in _refs.families_for_type(families, type_id)}
    undeclared = sorted({e["family"] for e in arrived["refs"]["pool"] if e.get("family")} - known)
    return {"subject": f"{type_id}/{subject_id}", "name": arrived["name"], "provenance": prov,
            "files_landed": landed, "files_already_there": already,
            "files_not_in_manifest": extras,
            "links_connected": [l["id"] for l in kept_links],
            "links_not_connected": [{"rel": l["rel"], "id": l["id"]} for l in lost_links],
            "pairs_connected": [r["with"] for r in kept_pairs],
            "pairs_not_connected": [r["with"] for r in lost_pairs],
            "families_not_declared": undeclared, "flags_raised": len(flags)}
