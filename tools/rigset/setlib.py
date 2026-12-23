"""The rig set's manifest and its contract (DD #2708).

The manifest is the contract, in the mesh set's shape: one entry per
rigged specimen, naming where the specimen came from (a standing
artefact on the record, an enrolled entry of this set it was built
over, or a corpus-v2 base it was rigged from), the verdict the set
holds it to, the claim classes a flag on it must carry, its kind of
knowledge (natural — a standing artefact of the line; manufactured —
built in a defect's shape for this set), the ground its verdict rests
on stated in words, and the measurements taken at enrolment.

Expected verdicts, in the set's words:

  clean    no flag is owed on this rig: every vertex weighted, the
           surface following the bones under the authored walk rows
  flagged  a flag IS owed, carrying one of the entry's expected claim
           classes

The claim classes are the rig seat's vocabulary (DD #2709's scope):
the weight-defect family (frozen, unweighted_region,
under_weighted_region, wrong_region_weights), the motion-follow
family (motion_shortfall), and the rig fit's own states (proportion,
grounding). The artefact itself lives in the set home, never in the
repo — the manifest carries its sha256 so a home can be checked
against the contract, and verify.py recomputes the enrolment
measurements by direct read of the artefact, so an entry whose
artefact moved under it reads stale and is named.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

SCHEMA = "dd.rig-set/1"
MANIFEST_NAME = "manifest.yaml"

KINDS = ("good", "defect")
VERDICTS = ("clean", "flagged")
KNOWLEDGE = ("natural", "manufactured")
CLAIMS = ("frozen", "unweighted_region", "under_weighted_region",
          "wrong_region_weights", "motion_shortfall", "proportion", "grounding")
REGIONS = ("head", "arm_l", "arm_r", "leg_l", "leg_r")

# The enrolment measurements every entry carries — verify.py recomputes
# each by direct read of the artefact and compares.
MEASURE_KEYS = ("verts", "faces", "pieces", "bones", "height", "weighted_verts",
                "unweighted_verts", "per_bone_strongest", "regions",
                "travel_max", "travel_mean", "moved_fraction", "bone_travel_max",
                "min_z", "max_z", "foot_min_z", "head_band_width_share")


def load_manifest(path: Path) -> dict:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: not a rig-set manifest")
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
        if entry.get("knowledge") not in KNOWLEDGE:
            problems.append(f"{where}: knowledge is {entry.get('knowledge')!r}, "
                            f"expected one of {KNOWLEDGE}")
        expected = entry.get("expected") or {}
        if expected.get("verdict") not in VERDICTS:
            problems.append(f"{where}: expected.verdict is {expected.get('verdict')!r}, "
                            f"expected one of {VERDICTS}")
        if entry.get("kind") == "good" and expected.get("verdict") != "clean":
            problems.append(f"{where}: a good entry must expect clean")
        if entry.get("kind") == "defect" and expected.get("verdict") != "flagged":
            problems.append(f"{where}: a defect entry must expect flagged")
        claims = expected.get("claims") or []
        if expected.get("verdict") == "flagged" and not claims:
            problems.append(f"{where}: a flagged entry names no expected claim classes")
        if expected.get("verdict") == "clean" and claims:
            problems.append(f"{where}: a clean entry names claim classes")
        for cls in claims:
            if cls not in CLAIMS:
                problems.append(f"{where}: expected claim class {cls!r} is not a rig-set class")
        if not str(entry.get("ground") or "").strip():
            problems.append(f"{where}: no ground stated")
        source = entry.get("source") or {}
        if not source.get("base") and not str(source.get("record") or "").strip():
            problems.append(f"{where}: source names neither an enrolled base entry "
                            f"nor a record")
        if not entry.get("artefact"):
            problems.append(f"{where}: no artefact path")
        if not entry.get("sha256"):
            problems.append(f"{where}: no sha256")
        if "unweighted_region" in claims or "under_weighted_region" in claims:
            if entry.get("region") not in REGIONS:
                problems.append(f"{where}: a region claim names no region in {REGIONS}")
        if "under_weighted_region" in claims or "motion_shortfall" in claims:
            factor = entry.get("factor")
            if not isinstance(factor, (int, float)) or isinstance(factor, bool) \
                    or not 0 < factor < 1:
                problems.append(f"{where}: factor is {factor!r}, expected a number in (0, 1)")
        if "motion_shortfall" in claims and not source.get("base"):
            problems.append(f"{where}: a motion-shortfall entry names no enrolled base "
                            f"to read its travel against")
        if "proportion" in claims and not source.get("base"):
            problems.append(f"{where}: a proportion entry names no enrolled base "
                            f"to read its head band against")
        if "grounding" in claims and entry.get("grounding_form") not in ("float", "sunk"):
            problems.append(f"{where}: a grounding entry names no grounding_form "
                            f"('float' or 'sunk')")
        enrolment = entry.get("enrolment") or {}
        for key in MEASURE_KEYS:
            if key not in enrolment:
                problems.append(f"{where}: enrolment lacks {key}")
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
