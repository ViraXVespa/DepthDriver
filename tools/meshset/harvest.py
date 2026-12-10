"""Harvest the known-verdict mesh set from the smoke ledger (#801).

Three verbs:

  propose   read a ledger and name the enrolment candidates: kept
            passes (good candidates), machine-failed meshes with a
            preserved artifact (defect candidates, the machine's named
            charge proposed as the expected claim class), and
            machine-failed mesh cases whose artifact is not preserved
            (pending — they enrol when a run preserves one, per the
            design's staying-current rule)
  enrol     copy one case's kept (or failed) mesh and its front
            reference picture into the set home, take the enrolment
            measurements, and write the manifest entry. The declared
            structure comes from the case itself where the case
            declares measures (the production path's own reading);
            --declare adds enrolment-declared parts for subjects whose
            cases carry none, and the manifest says which is which.
  construct build one construction entry from an enrolled base,
            verified by its claim's check before it is written
  verify    validate the manifest and recompute every entry against
            its home; stale entries are named, not silently passed

The manifest is the contract and lives in the repo; the meshes live in
the set home beside the ledger. Nothing here writes to the ledger or
the artifacts store — harvest reads both, read-only.
"""
from __future__ import annotations

import argparse
import json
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
    art = _mesh_artifact(entry) or _fail_mesh_artifact(entry)
    if art is None:
        # The store's kept slot may still hold the mesh (a job that
        # ended failed before its entry named the artifact).
        slot = artifacts_mod.root(ledger_file) / artifacts_mod.case_key(case_id) / "latest"
        glbs = sorted(slot.glob("*.glb")) if slot.is_dir() else []
        if not glbs:
            raise SystemExit(f"{case_id}: no preserved mesh artifact to enrol")
        src_mesh = glbs[0]
        src_ref = None
    else:
        src_mesh = artifacts_mod.home(ledger_file) / art["path"]
        ref = _front_reference(entry)
        src_ref = artifacts_mod.home(ledger_file) / ref["path"] if ref else None
    (home / "meshes").mkdir(parents=True, exist_ok=True)
    mesh_rel = f"meshes/{entry_id}.glb"
    shutil.copy2(src_mesh, home / mesh_rel)
    reference_rel = None
    if src_ref is not None and Path(src_ref).is_file():
        (home / "refs").mkdir(parents=True, exist_ok=True)
        reference_rel = f"refs/{entry_id}{Path(src_ref).suffix.lower()}"
        shutil.copy2(src_ref, home / reference_rel)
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
        "source": {"case": case_id, "run_at": entry.get("at"),
                   "slot": (art or {}).get("slot") or "latest"},
        "mesh": mesh_rel,
        "reference": reference_rel,
        "sha256": setlib.sha256_of(home / mesh_rel),
        "machine_verdict": entry.get("verdict"),
        "expected": {"verdict": "clean" if kind == "good" else "flagged",
                     "claims": claims if kind == "defect" else []},
        "declared_parts": declared,
        "declared_source": ("the case's own measures" if case_declared and not enrolment_declared
                            else "enrolment" if enrolment_declared else "none"),
        "gates": gates,
        "one_body": case_id.startswith("workflow:"),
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
    reference_rel = None
    if base.get("reference"):
        (home / "refs").mkdir(parents=True, exist_ok=True)
        reference_rel = f"refs/{entry_id}{Path(base['reference']).suffix.lower()}"
        shutil.copy2(base_ref, home / reference_rel)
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
    new_entry = {
        "id": entry_id,
        "kind": "defect",
        "source": {"case": base["source"].get("case"), "recipe": recipe, "base": base_id,
                   **({"side": side} if recipe == "limb_removed" else {})},
        "mesh": mesh_rel,
        "reference": reference_rel,
        "sha256": setlib.sha256_of(home / mesh_rel),
        "machine_verdict": machine_verdict,
        "expected": {"verdict": "flagged", "claims": claims},
        "declared_parts": base.get("declared_parts") or [],
        "declared_source": base.get("declared_source"),
        "gates": base.get("gates"),
        "one_body": base.get("one_body", True),
        "enrolment": enrolment,
        "construction_check": {"class": settled["class"], "outcome": settled["outcome"],
                               "reason": settled["reason"],
                               "measurements": settled["measurements"]},
        "note": note,
    }
    _upsert(manifest, new_entry)
    _save_doc(manifest_path, manifest)
    return new_entry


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
