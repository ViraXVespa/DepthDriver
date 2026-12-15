"""The mesh set's manifest and its enrolment measurements (#801).

The manifest is the contract: one entry per mesh, naming where the mesh
came from (a ledger run, or a construction recipe over a kept base),
the verdict the set holds it to, the claim classes a flag on it must
carry, the structure its subject declares, and the measurements taken
at enrolment. It also names the reference pictures the review
presents — every picture the enrolled run was given, the primary
(the front picture, whose silhouette the settlement reads) first,
each under the role the run recorded — and the prompt the enrolled
run was given, so a reading presents the enrolment's own pictures
and ask, never a later run's (issues #2156, #2158). The GLB itself lives in the set home (beside the smoke
ledger on the machine that runs reviews), never in the repo — the
manifest carries its sha256 so a home can be checked against the
contract, and `verify_entry` recomputes the enrolment measurements so
an entry whose base moved under it reads stale and is named, the same
discipline as smoke fingerprints.

Expected verdicts, in the set's words:

  clean    no flag is owed on this mesh, whatever a reviewer says —
           its suspicions must all end refuted or indeterminate
  flagged  a flag IS owed: at least one suspicion (the reviewer's, or
           the structural source's) must end corroborated, carrying
           one of the entry's expected claim classes

A machine-failed entry is enrolled `flagged` with the machine's named
charge as its expected class: corroboration's job there is agreement,
recorded — the flag itself already stands on the machine verdict, and
the review path writes no second one (slice 2's rule).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from depthdriver.drivers import proportion
from depthdriver.mesh import corroborate as cor
from depthdriver.mesh import glb

SCHEMA = "dd.mesh-set/1"
MANIFEST_NAME = "manifest.yaml"

KINDS = ("good", "defect")
VERDICTS = ("clean", "flagged")


def load_manifest(path: Path) -> dict:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: not a mesh-set manifest")
    return doc


def validate_manifest(doc: dict) -> list[str]:
    """Problems with a manifest document, in plain words."""
    problems: list[str] = []
    if doc.get("schema") != SCHEMA:
        problems.append(f"schema is {doc.get('schema')!r}, expected {SCHEMA!r}")
    entries = doc.get("entries")
    if not isinstance(entries, list) or not entries:
        problems.append("the manifest holds no entries")
        return problems
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        where = f"entries[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{where}: not a mapping")
            continue
        eid = entry.get("id")
        if not eid or not isinstance(eid, str):
            problems.append(f"{where}: no id")
            continue
        where = f"entry {eid}"
        if eid in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(eid)
        if entry.get("kind") not in KINDS:
            problems.append(f"{where}: kind is {entry.get('kind')!r}, expected one of {KINDS}")
        expected = entry.get("expected") or {}
        if expected.get("verdict") not in VERDICTS:
            problems.append(f"{where}: expected.verdict is {expected.get('verdict')!r}, "
                            f"expected one of {VERDICTS}")
        if entry["kind"] == "good" and expected.get("verdict") != "clean":
            problems.append(f"{where}: a good entry must expect clean")
        if entry["kind"] == "defect" and expected.get("verdict") != "flagged":
            problems.append(f"{where}: a defect entry must expect flagged")
        if expected.get("verdict") == "flagged" and not expected.get("claims"):
            problems.append(f"{where}: a flagged entry names no expected claim classes")
        for cls in expected.get("claims") or []:
            if cls not in cor._CHECKS:
                problems.append(f"{where}: expected claim class {cls!r} has no check")
        source = entry.get("source") or {}
        if not source.get("case") and not source.get("recipe"):
            problems.append(f"{where}: source names neither a ledger case nor a recipe")
        if source.get("recipe") and not source.get("base"):
            problems.append(f"{where}: a construction names no base entry")
        if "prompt" in source and not isinstance(source.get("prompt"), str):
            problems.append(f"{where}: source.prompt is not text")
        references = entry.get("references")
        if references is not None:
            if not isinstance(references, list) or not references:
                problems.append(f"{where}: references is not a non-empty list")
            else:
                for j, ref in enumerate(references):
                    if not isinstance(ref, dict) or not ref.get("path"):
                        problems.append(f"{where}: references[{j}] names no path")
                first = references[0] if isinstance(references[0], dict) else {}
                if first.get("path") != entry.get("reference"):
                    problems.append(f"{where}: reference is not the first of the "
                                    f"entry's enrolled reference pictures")
        if not entry.get("mesh"):
            problems.append(f"{where}: no mesh path")
        if not entry.get("sha256"):
            problems.append(f"{where}: no sha256")
        for part in entry.get("declared_parts") or []:
            if part not in cor.PARTS:
                problems.append(f"{where}: declared part {part!r} is not a corroborate part")
        enrolment = entry.get("enrolment") or {}
        for key in ("verts", "faces", "pieces", "largest_share"):
            if key not in enrolment:
                problems.append(f"{where}: enrolment lacks {key}")
    for row in doc.get("pending") or []:
        if not isinstance(row, dict) or not row.get("case"):
            problems.append("a pending row names no case")
        elif not row.get("reason"):
            problems.append(f"pending {row['case']}: carries no reason it is waiting")
    ids = {e.get("id") for e in entries if isinstance(e, dict)}
    for entry in entries:
        if isinstance(entry, dict):
            base = (entry.get("source") or {}).get("base")
            if base and base not in ids:
                problems.append(f"entry {entry.get('id')}: base {base!r} is not in the set")
    return problems


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def measure_glb(mesh_path: Path, reference_path: Path | None = None,
                gates: dict | None = None) -> dict:
    """The enrolment measurements for one mesh: the counts and shares
    the manifest records, the head steps (the missing-head instrument),
    and — where the entry carries proportion gates — the gate verdict
    the machine judge reads. Everything here is recomputed by
    verify_entry; a number that moved names the entry stale."""
    pts, faces = glb.load(Path(mesh_path))
    if len(faces):
        share, pieces = glb.largest_share(faces, len(pts))
        share_out: float | None = round(float(share), 4)
    else:
        # No triangles: there are no pieces, and the share is unmeasured
        # (None) — never the vacuous 1.0 a point cloud would otherwise
        # enrol as, a perfectly unified body that has no pieces at all.
        pieces, share_out = 0, None
    out: dict = {
        "verts": int(len(pts)),
        "faces": int(len(faces)),
        "pieces": int(pieces),
        "largest_share": share_out,
    }
    ctx = cor.load_context(Path(mesh_path), reference_path)
    out["head_step"] = cor._head_step(ctx["front"])
    if ctx.get("reference"):
        out["reference_head_step"] = cor._head_step(ctx["reference"]["profile"])
    if gates:
        verdict = proportion.check_glb(Path(mesh_path), gates)
        out["proportion_failed"] = list(verdict.get("failed") or [])
    panel = proportion.panel_verdict(Path(mesh_path))
    out["panel"] = bool(panel)
    return out


def verify_entry(entry: dict, home: Path) -> list[str]:
    """Recompute one entry against its home: the file is there, it is
    the file the manifest hashed, and its measurements still read as
    enrolled. Returns problems; empty means the entry stands."""
    problems: list[str] = []
    mesh_path = home / entry["mesh"]
    if not mesh_path.is_file():
        return [f"{entry['id']}: mesh {entry['mesh']} is not in the set home"]
    digest = sha256_of(mesh_path)
    if digest != entry["sha256"]:
        problems.append(f"{entry['id']}: sha256 moved ({digest[:12]}… != "
                        f"{entry['sha256'][:12]}…) — the file is not the enrolled mesh")
        return problems
    reference_path = home / entry["reference"] if entry.get("reference") else None
    if entry.get("reference") and not (reference_path and reference_path.is_file()):
        problems.append(f"{entry['id']}: reference {entry['reference']} is not in the set home")
        reference_path = None
    for ref in entry.get("references") or []:
        if not (home / ref["path"]).is_file():
            problems.append(f"{entry['id']}: reference {ref['path']} is not in the set home")
    now = measure_glb(mesh_path, reference_path, entry.get("gates"))
    enrolled = entry.get("enrolment") or {}
    for key in ("verts", "faces", "pieces", "largest_share", "head_step",
                "reference_head_step", "proportion_failed", "panel"):
        if key in enrolled and enrolled[key] != now.get(key):
            problems.append(f"{entry['id']}: enrolment {key} reads {now.get(key)!r} now, "
                            f"manifest says {enrolled[key]!r} — stale")
    return problems


def verify_manifest(doc: dict, home: Path) -> list[str]:
    problems = validate_manifest(doc)
    if problems:
        return problems
    for entry in doc["entries"]:
        problems.extend(verify_entry(entry, home))
    return problems
