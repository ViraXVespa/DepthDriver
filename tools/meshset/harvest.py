"""Harvest the known-verdict mesh set from the smoke ledger (#801).

Four verbs:

  propose   read a ledger and name the enrolment candidates: kept
            passes (good candidates), machine-failed meshes with a
            preserved artifact (defect candidates, the machine's named
            charge proposed as the expected claim class), and
            machine-failed mesh cases whose artifact is not preserved
            (pending — they enrol when a run preserves one, per the
            design's staying-current rule)
  enrol     copy one case's kept (or failed) mesh and its reference
            pictures — every picture the run recorded, the front
            picture first, each under the role the run recorded —
            into the set home, record the run's own prompt as the
            entry's presented prompt, take the enrolment
            measurements, and write the manifest entry. The declared
            structure comes from the case itself where the case
            declares measures (the production path's own reading);
            --declare adds enrolment-declared parts for subjects whose
            cases carry none, and the manifest says which is which.
            Enrolment also writes the entry's recreation record
            (issue #945): the run's full ask, and each reference
            picture's store path and sha256, so the set can be
            recreated from the repo's records.
  construct build one construction entry from an enrolled base,
            verified by its claim's check before it is written
  record-recreation
            write the recreation record for an entry enrolled before
            the record existed, taken from the ledger entry enrolment
            used — matched on the enrolled run's timestamp, and
            refusing a ledger whose standing run has moved past it.
            The reference pictures pair to the run's recorded inputs
            in enrolment's own order, each pair hash-checked: a
            picture whose bytes are not the recorded input's ends
            the act named
  verify    validate the manifest and recompute every entry against
            its home; stale entries are named, not silently passed

The manifest is the contract and lives in the repo; the meshes live in
the set home beside the ledger. Nothing here writes to the ledger or
the artifacts store — harvest reads both, read-only.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from depthdriver.mesh import corroborate as cor  # noqa: E402
from depthdriver.smoke import artifacts as artifacts_mod  # noqa: E402
from depthdriver.smoke import cases as cases_mod  # noqa: E402
from depthdriver.smoke import ledger as ledger_mod  # noqa: E402
from depthdriver.smoke import review as review_mod  # noqa: E402
from tools.meshset import construct as construct_mod  # noqa: E402
from tools.meshset import setlib  # noqa: E402

# The machine's named charges, as they appear in a failed entry's
# problems, and the claim class each names. The harvest proposes; the
# person enrolling confirms (the manifest records what was confirmed).
CHARGE_CLASSES = (
    ("head_wide", "proportion"), ("head_narrow", "proportion"),
    ("thigh_thick", "proportion"), ("thigh_thin", "proportion"),
    ("calf_thick", "proportion"), ("calf_thin", "proportion"),
    ("background_panel", "panel"), ("fragmented", "detachment"),
)


def _mesh_artifact(entry: dict) -> dict | None:
    for art in entry.get("artifacts") or []:
        if art.get("kind") == "mesh":
            return art
    return None


def _fail_mesh_artifact(entry: dict) -> dict | None:
    for art in entry.get("fail_artifacts") or []:
        if art.get("kind") == "mesh":
            return art
    return None


def _front_reference(entry: dict) -> dict | None:
    """The run's front reference picture: the silhouette if there is
    one, else a front view, else the first picture it was given."""
    images = [i for i in entry.get("inputs") or [] if i.get("kind") == "image"]
    for wanted in ("silhouette", "front"):
        for image in images:
            if wanted in Path(image.get("path") or "").name:
                return image
    return images[0] if images else None


def _reference_pictures(entry: dict) -> list[dict]:
    """Every reference picture the run recorded, as [{input, role}],
    front first: the front picture leads — it is the silhouette the
    corroboration context reads — and the rest follow in the run's
    recorded order. For a multi-view run those are the views the body
    was built from, and the review presents all of them: an entry
    that enrolled only the front picture presented one picture under
    a scenario naming four (issue #2156). Each picture carries the
    role the run recorded for it, the words the review names it by.
    A run that recorded no picture enrols none."""
    images = [i for i in entry.get("inputs") or [] if i.get("kind") == "image"]
    front = _front_reference(entry)
    ordered = ([front] if front is not None else []) + \
        [image for image in images if image is not front]
    return [{"input": image,
             "role": str(image.get("role") or image.get("name")
                         or "reference picture")}
            for image in ordered]


def _proposed_claims(entry: dict) -> list[str]:
    text = " ".join(entry.get("problems") or [])
    return sorted({cls for token, cls in CHARGE_CLASSES if token in text})


def _case_expectations(case_id: str) -> tuple[dict | None, list[str]]:
    cases = {c.id: c for c in cases_mod.derive_cases()}
    case = cases.get(case_id)
    if case is None:
        return None, []
    return review_mod._mesh_expectations(case)


def propose(ledger_file: Path) -> list[dict]:
    doc = ledger_mod.load(ledger_file)
    cases = {c.id: c for c in cases_mod.derive_cases()}
    out: list[dict] = []
    root = artifacts_mod.root(ledger_file)
    for case_id, entry in sorted((doc.get("cases") or {}).items()):
        case = cases.get(case_id)
        if case is None or case.judge != "mesh":
            continue
        kept = _mesh_artifact(entry)
        failed = _fail_mesh_artifact(entry)
        row: dict = {"case": case_id, "verdict": entry.get("verdict"), "at": entry.get("at")}
        if entry.get("verdict") == "fail":
            row["claims"] = _proposed_claims(entry)
            if failed:
                row["proposal"] = "defect"
                row["mesh"] = failed.get("path")
            elif kept:
                row["proposal"] = "defect"
                row["mesh"] = kept.get("path")
                row["note"] = "the failing run's mesh stands in the kept slot"
            elif (root / artifacts_mod.case_key(case_id) / "latest").is_dir() and \
                    any((root / artifacts_mod.case_key(case_id) / "latest").glob("*.glb")):
                row["proposal"] = "defect"
                row["mesh"] = next((root / artifacts_mod.case_key(case_id)
                                    / "latest").glob("*.glb")).relative_to(
                                        artifacts_mod.home(ledger_file)).as_posix()
                row["note"] = ("the entry names no artifact, but the store's kept "
                               "slot holds a mesh — enrolment verifies it by measurement")
            else:
                row["proposal"] = "pending"
                row["note"] = "machine-failed, but no mesh artifact is preserved yet"
        elif kept:
            row["proposal"] = "good"
            row["mesh"] = kept.get("path")
        else:
            continue
        out.append(row)
    return out


def _load_doc(manifest_path: Path) -> dict:
    if manifest_path.is_file():
        return setlib.load_manifest(manifest_path)
    return {"schema": setlib.SCHEMA, "set": "mesh-review-known-verdict", "entries": []}


def _save_doc(manifest_path: Path, doc: dict) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _upsert(doc: dict, entry: dict) -> None:
    doc["entries"] = [e for e in doc.get("entries") or [] if e.get("id") != entry["id"]]
    doc["entries"].append(entry)


def enrol_case(ledger_file: Path, home: Path, manifest_path: Path, *, case_id: str,
               entry_id: str, kind: str, declare: list[str], claims: list[str],
               note: str) -> dict:
    doc_ledger = ledger_mod.load(ledger_file)
    entry = (doc_ledger.get("cases") or {}).get(case_id)
    if entry is None:
        raise SystemExit(f"no ledger entry for {case_id}")
    kept = _mesh_artifact(entry)
    failed = _fail_mesh_artifact(entry)
    art = kept or failed
    # The ask of the run whose mesh enrols (issue #945): the failing
    # run's request when the enrolled mesh is its artifact, else the
    # latest run's — the same choice the artifact selection makes.
    ask = (entry.get("fail_request") if kept is None and failed is not None
           else entry.get("request"))
    if art is None:
        # The store's kept slot may still hold the mesh (a job that
        # ended failed before its entry named the artifact).
        slot = artifacts_mod.root(ledger_file) / artifacts_mod.case_key(case_id) / "latest"
        glbs = sorted(slot.glob("*.glb")) if slot.is_dir() else []
        if not glbs:
            raise SystemExit(f"{case_id}: no preserved mesh artifact to enrol")
        src_mesh = glbs[0]
        mesh_source = src_mesh.relative_to(artifacts_mod.home(ledger_file)).as_posix()
        pictures: list[dict] = []
    else:
        src_mesh = artifacts_mod.home(ledger_file) / art["path"]
        mesh_source = art["path"]
        pictures = _reference_pictures(entry)
    (home / "meshes").mkdir(parents=True, exist_ok=True)
    mesh_rel = f"meshes/{entry_id}.glb"
    shutil.copy2(src_mesh, home / mesh_rel)
    references_rel: list[dict] = []
    recreation_inputs: list[dict] = []
    used_names: set[str] = set()
    for picture in pictures:
        src = artifacts_mod.home(ledger_file) / picture["input"]["path"]
        if not Path(src).is_file():
            continue
        (home / "refs").mkdir(parents=True, exist_ok=True)
        suffix = Path(src).suffix.lower()
        if not references_rel:
            name = f"{entry_id}{suffix}"
        else:
            stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(src).stem).strip("-") or "view"
            name = f"{entry_id}-{stem}{suffix}"
            n = 2
            while name in used_names:
                name = f"{entry_id}-{stem}-{n}{suffix}"
                n += 1
        used_names.add(name)
        rel = f"refs/{name}"
        shutil.copy2(src, home / rel)
        references_rel.append({"path": rel, "role": picture["role"]})
        recreation_inputs.append({"path": rel, "role": picture["role"],
                                  "store": picture["input"]["path"],
                                  "sha256": setlib.sha256_of(home / rel)})
    reference_rel = references_rel[0]["path"] if references_rel else None
    gates, case_declared = _case_expectations(case_id)
    declared = list(case_declared)
    enrolment_declared = [p for p in declare if p not in declared]
    declared += enrolment_declared
    manifest = _load_doc(manifest_path)
    enrolment = setlib.measure_glb(home / mesh_rel,
                                   home / reference_rel if reference_rel else None, gates)
    new_entry = {
        "id": entry_id,
        "kind": kind,
        # The enrolled run's own prompt, recorded at enrolment: the
        # reading presents this text, never whatever run stands
        # latest for the case when the instrument runs (issue #2158).
        # A run that sent no text prompt records the empty string —
        # the promptless slot is the honest presentation of it.
        "source": {"case": case_id, "run_at": entry.get("at"),
                   "slot": (art or {}).get("slot") or "latest",
                   "prompt": (entry.get("request") or {}).get("prompt") or ""},
        "mesh": mesh_rel,
        "reference": reference_rel,
        **({"references": references_rel} if references_rel else {}),
        "sha256": setlib.sha256_of(home / mesh_rel),
        # The recreation record (issue #945): the enrolled run's full
        # ask and its inputs' provenance, so a clean machine can
        # specify this entry's recreation from the repo alone. The
        # host stack the enrolled run ran against rides beside the
        # ask (issue #2828), carried from the run's ledger entry as
        # it stands — an entry recorded before the stack was kept
        # carries the thin build read, and one with no server block
        # enrols None: the absence is stated, never filled in.
        "recreation": {"ask": ask, "inputs": recreation_inputs,
                       "mesh_source": mesh_source,
                       "host": entry.get("server")},
        "machine_verdict": entry.get("verdict"),
        "expected": {"verdict": "clean" if kind == "good" else "flagged",
                     "claims": claims if kind == "defect" else []},
        "declared_parts": declared,
        "declared_source": ("the case's own measures" if case_declared and not enrolment_declared
                            else "enrolment" if enrolment_declared else "none"),
        # The piece-count declaration (issue #2599): the entry's own
        # enrolled piece count — the structure the subject stands in
        # as enrolled, its judge's tolerated structure. A mesh with
        # no triangles enrols no count and carries no declaration;
        # the determination reads it indeterminate, named.
        **({"declared_pieces": enrolment["pieces"]} if enrolment.get("pieces") else {}),
        "gates": gates,
        "enrolment": enrolment,
        "note": note,
    }
    _upsert(manifest, new_entry)
    _save_doc(manifest_path, manifest)
    return new_entry


def enrol_construction(home: Path, manifest_path: Path, *, base_id: str, recipe: str,
                       entry_id: str, side: str, note: str) -> dict:
    manifest = _load_doc(manifest_path)
    base = next((e for e in manifest["entries"] if e["id"] == base_id), None)
    if base is None:
        raise SystemExit(f"base entry {base_id} is not in the manifest")
    base_glb = home / base["mesh"]
    base_ref = home / base["reference"] if base.get("reference") else None
    (home / "meshes").mkdir(parents=True, exist_ok=True)
    mesh_rel = f"meshes/{entry_id}.glb"
    kw: dict = {}
    if recipe == "limb_removed":
        kw["side"] = side
    if recipe == "proportion_break":
        if not base.get("gates"):
            raise SystemExit("proportion_break needs a base whose case declares gates")
        kw["gates"] = base["gates"]
    construct_mod.build(recipe, base_glb, home / mesh_rel, **kw)
    settled = construct_mod.verify_construction(
        recipe, home / mesh_rel, base_ref,
        declared_parts=base.get("declared_parts"), gates=base.get("gates"),
        side=side if recipe == "limb_removed" else None)
    if settled["outcome"] != cor.CORROBORATED:
        (home / mesh_rel).unlink(missing_ok=True)
        raise SystemExit(f"construction {recipe} on {base_id} did not corroborate: "
                         f"{settled['outcome']} — {settled['reason']}")
    # The construction presents its base's pictures — all of them,
    # under the construction's own names, roles kept (issue #2156):
    # a base enrolled before the list existed carries the lone
    # primary, which presents under the standing role.
    base_references = base.get("references") or (
        [{"path": base["reference"], "role": "The picture it built from"}]
        if base.get("reference") else [])
    references_rel: list[dict] = []
    for ref in base_references:
        src = home / ref["path"]
        if not src.is_file():
            continue
        (home / "refs").mkdir(parents=True, exist_ok=True)
        name = Path(ref["path"]).name
        if name.startswith(base_id):
            name = entry_id + name[len(base_id):]
        else:
            name = f"{entry_id}-{name}"
        rel = f"refs/{name}"
        shutil.copy2(src, home / rel)
        references_rel.append({"path": rel,
                               "role": ref.get("role") or "The picture it built from"})
    reference_rel = references_rel[0]["path"] if references_rel else None
    enrolment = setlib.measure_glb(home / mesh_rel,
                                   home / reference_rel if reference_rel else None,
                                   base.get("gates"))
    # The construction's machine verdict, measured — not assumed from
    # the recipe: the gates' own reading of the constructed mesh (a
    # headless mesh on a gated base may or may not trip a measure;
    # the set records what the gates actually said).
    if enrolment.get("panel"):
        machine_verdict = "fail"
    elif base.get("gates"):
        machine_verdict = "fail" if enrolment.get("proportion_failed") else "pass"
    else:
        machine_verdict = "pass"
    claims = [construct_mod.EXPECTED_CLASS[recipe]]
    if recipe == "duplicated_part":
        claims.append("detachment")  # the copy is also a second component; the manifest says both
    source = {"case": base["source"].get("case"), "recipe": recipe, "base": base_id,
              **({"side": side} if recipe == "limb_removed" else {})}
    if (base.get("source") or {}).get("prompt") is not None:
        # The construction is judged as a run of its base's case: the
        # prompt it presents is the base enrolment's recorded prompt
        # (issue #2158), copied with the enrolment, not re-read from
        # the case's standing ledger entry at instrument time.
        source["prompt"] = base["source"]["prompt"]
    base_pieces = cor.resolve_declared_pieces(base)[0]
    new_entry = {
        "id": entry_id,
        "kind": "defect",
        "source": source,
        "mesh": mesh_rel,
        "reference": reference_rel,
        **({"references": references_rel} if references_rel else {}),
        "sha256": setlib.sha256_of(home / mesh_rel),
        "machine_verdict": machine_verdict,
        "expected": {"verdict": "flagged", "claims": claims},
        "declared_parts": base.get("declared_parts") or [],
        "declared_source": base.get("declared_source"),
        # The piece-count declaration (issue #2599): the base entry's
        # resolved count — a construction's subject is its base body,
        # so the determination reads the construction against the
        # structure its base declares.
        **({"declared_pieces": base_pieces} if base_pieces else {}),
        "gates": base.get("gates"),
        "enrolment": enrolment,
        "construction_check": {"class": settled["class"], "outcome": settled["outcome"],
                               "reason": settled["reason"],
                               "measurements": settled["measurements"]},
        "note": note,
    }
    _upsert(manifest, new_entry)
    _save_doc(manifest_path, manifest)
    return new_entry


def record_recreation(ledger_file: Path, home: Path, manifest_path: Path, *,
                      entry_id: str) -> dict:
    """Write the recreation record (issue #945) for an entry enrolled
    before the record existed, taken from the ledger entry enrolment
    used. The ledger's standing entry for the case must still be the
    enrolled run — matched on source.run_at — because the record is
    the enrolled run's own evidence: a ledger that has moved past it
    is named, never silently substituted (the ledger's own rule:
    recorded from what was sent, never reconstructed later). The
    reference pictures pair to the run's recorded inputs in
    enrolment's own order, each pair hash-checked — the home copy's
    sha256 against the store file's — so the record names the store
    path of the very bytes the home holds; a pair that does not
    hash-match ends the act named, with nothing written."""
    manifest = _load_doc(manifest_path)
    entry = next((e for e in manifest["entries"] if e["id"] == entry_id), None)
    if entry is None:
        raise SystemExit(f"entry {entry_id} is not in the manifest")
    source = entry.get("source") or {}
    if source.get("recipe"):
        raise SystemExit(f"{entry_id}: a construction carries no recreation "
                         f"record — its recreation derives from its source")
    case_id = source.get("case")
    doc_ledger = ledger_mod.load(ledger_file)
    ledger_entry = (doc_ledger.get("cases") or {}).get(case_id)
    if ledger_entry is None:
        raise SystemExit(f"no ledger entry for {case_id}")
    if ledger_entry.get("at") != source.get("run_at"):
        raise SystemExit(
            f"{entry_id}: the ledger's standing run for {case_id} is "
            f"{ledger_entry.get('at')}, not the enrolled run "
            f"{source.get('run_at')} — the record is taken from the "
            f"enrolled run or not at all")
    kept = _mesh_artifact(ledger_entry)
    failed = _fail_mesh_artifact(ledger_entry)
    if source.get("slot") == "failing":
        art, ask = failed, ledger_entry.get("fail_request")
    else:
        art, ask = kept, ledger_entry.get("request")
    if art is not None:
        mesh_source = art["path"]
    else:
        mesh_source = (f"smoke-artifacts/{artifacts_mod.case_key(case_id)}"
                       f"/latest/{Path(entry['mesh']).name}")
    store_home = artifacts_mod.home(ledger_file)
    pictures = [picture for picture in _reference_pictures(ledger_entry)
                if (store_home / picture["input"]["path"]).is_file()]
    references = entry.get("references")
    if references is None:
        references = ([{"path": entry["reference"],
                        "role": "The picture it built from"}]
                      if entry.get("reference") else [])
    if len(pictures) != len(references):
        raise SystemExit(
            f"{entry_id}: the enrolled run's recorded inputs standing in "
            f"the store number {len(pictures)}, the manifest names "
            f"{len(references)} reference pictures — the record cannot "
            f"be paired")
    inputs: list[dict] = []
    for ref, picture in zip(references, pictures):
        digest = setlib.sha256_of(home / ref["path"])
        store_path = picture["input"]["path"]
        if setlib.sha256_of(store_home / store_path) != digest:
            raise SystemExit(
                f"{entry_id}: reference {ref['path']} is not the bytes of "
                f"the input enrolment copied ({store_path}) — the "
                f"recreation record cannot be completed from this ledger")
        inputs.append({"path": ref["path"],
                       "role": ref.get("role") or "The picture it built from",
                       "store": store_path, "sha256": digest})
    # The host stack rides beside the ask as enrolment records it
    # (issue #2828), from the same ledger entry: a backfilled record
    # and an enrolled one state the run's stack in the same form.
    entry["recreation"] = {"ask": ask, "inputs": inputs,
                           "mesh_source": mesh_source,
                           "host": ledger_entry.get("server")}
    manifest["entries"] = [entry if e["id"] == entry_id else e
                           for e in manifest["entries"]]
    _save_doc(manifest_path, manifest)
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="meshset-harvest", description=__doc__)
    sub = parser.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("propose")
    p.add_argument("--ledger", type=Path, default=None)

    p = sub.add_parser("enrol")
    p.add_argument("--ledger", type=Path, default=None)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--case", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--kind", choices=("good", "defect"), required=True)
    p.add_argument("--declare", default="", help="comma-separated enrolment-declared parts")
    p.add_argument("--claims", default="", help="comma-separated expected claim classes (defects)")
    p.add_argument("--note", default="")

    p = sub.add_parser("construct")
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--recipe", choices=construct_mod.RECIPES, required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--side", default="right")
    p.add_argument("--note", default="")

    p = sub.add_parser("record-recreation")
    p.add_argument("--ledger", type=Path, default=None)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--id", required=True)

    p = sub.add_parser("verify")
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.verb == "propose":
        ledger_file = args.ledger or ledger_mod.ledger_path()
        for row in propose(ledger_file):
            print(json.dumps(row))
        return 0
    if args.verb == "enrol":
        ledger_file = args.ledger or ledger_mod.ledger_path()
        entry = enrol_case(
            ledger_file, args.home, args.manifest, case_id=args.case, entry_id=args.id,
            kind=args.kind,
            declare=[p.strip() for p in args.declare.split(",") if p.strip()],
            claims=[c.strip() for c in args.claims.split(",") if c.strip()],
            note=args.note)
        print(yaml.safe_dump(entry, sort_keys=False, allow_unicode=True))
        return 0
    if args.verb == "construct":
        entry = enrol_construction(args.home, args.manifest, base_id=args.base,
                                   recipe=args.recipe, entry_id=args.id,
                                   side=args.side, note=args.note)
        print(yaml.safe_dump(entry, sort_keys=False, allow_unicode=True))
        return 0
    if args.verb == "record-recreation":
        ledger_file = args.ledger or ledger_mod.ledger_path()
        entry = record_recreation(
            ledger_file, args.home, args.manifest, entry_id=args.id)
        print(yaml.safe_dump(entry.get("recreation"), sort_keys=False,
                             allow_unicode=True))
        return 0
    if args.verb == "verify":
        doc = setlib.load_manifest(args.manifest)
        problems = setlib.verify_manifest(doc, args.home)
        for problem in problems:
            print("STALE/PROBLEM:", problem)
        print(f"{len(doc.get('entries') or [])} entries, {len(problems)} problems")
        return 1 if problems else 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
