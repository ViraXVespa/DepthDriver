"""The mesh set's manifest and its enrolment measurements (#801).

The manifest is the contract: one entry per mesh, naming where the mesh
came from (a ledger run, or a construction recipe over a kept base),
the verdict the set holds it to, the claim classes a flag on it must
carry, the structure its subject declares — its parts, and the piece
count it declares (`declared_pieces`, issue #2599: the detachment
determination reads the measured count against it; an entry that
predates the field resolves the declaration from its enrolment
record instead) — and the measurements taken at enrolment. It also names the reference pictures the review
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

Recreation forms (issue #2829): a manifest may carry a top-level
`recreation_forms` record, keyed by workflow case (an entry's
`source.case`), stating the form a case entry's recreation is
judged under. `byte-identity` — the standing form, and the form
every case stands under until a record says otherwise — holds the
recreated mesh to the enrolled sha256 and the enrolment measures
exactly. `measures-tolerance` judges the recreation on its recorded
measures (verts, faces, pieces, largest_share) inside stated bands
instead: the form for a generation class proved byte-nondeterministic
by a determinism read of the #945 run's shape, which the record
names as its `earned_by`. The bands are relative for verts and
faces, absolute for largest_share, and a count slack for pieces.
`recreation_verdict` is the judge: it returns a verdict record
naming the form that judged the entry and every measure's read
against its band; `verify_entry` keeps its own byte-exact duty over
standing homes, unchanged.

Recreation (issue #945): a case entry may carry a `recreation` record —
everything a clean machine needs to specify the entry's recreation.
`ask` is the enrolled run's full request record, verbatim from the
ledger (the manifest's `source.prompt` alone could not specify a
re-run); `inputs` names each enrolled reference picture's
artifacts-store path and sha256, so a recreated home's pictures are
checked by content, not by presence; `mesh_source` is the store path
the enrolled mesh was copied from. A construction entry carries no
such record: its recreation derives from its `source` (recipe over a
named base, rebuilt by construct.py's deterministic edits), and a
block standing on one is a contract break. The corpus v2 variant form
(`source.constructed: good-variant` — a stated construction factor
over a named base, #945) is a construction in the same sense. The record's absence is
not a contract break either — the standing set's entries predate it —
it is a readiness fact, and recreate.py's plan is what names it.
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

# The recreation forms a manifest's `recreation_forms` record may
# state (issue #2829), and the measures the tolerance form judges.
RECREATION_FORMS = ("byte-identity", "measures-tolerance")
MEASURES = ("verts", "faces", "pieces", "largest_share")
# Bands read relative to the enrolled measure; the rest are absolute
# (a share's movement, a piece count's slack).
RELATIVE_BANDS = ("verts", "faces")

# The keys of a ledger request record (depthdriver/smoke/ledger.py):
# what was actually asked of the model, recorded by the runner from
# what was sent. A recreation record's ask is that record, verbatim.
ASK_KEYS = ("prompt", "negative", "seed", "size", "workflow", "settings", "models")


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
    problems.extend(recreation_forms_problems(doc))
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
        if source.get("constructed") == "good-variant":
            if not source.get("base"):
                problems.append(f"{where}: the variant construction names "
                                f"no base entry")
            factor = source.get("construction_factor")
            if (not isinstance(factor, (int, float))
                    or isinstance(factor, bool) or factor <= 0):
                problems.append(f"{where}: the variant construction states "
                                f"no construction factor")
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
        declared_pieces = entry.get("declared_pieces")
        if declared_pieces is not None and (
                not isinstance(declared_pieces, int)
                or isinstance(declared_pieces, bool) or declared_pieces < 1):
            problems.append(f"{where}: declared_pieces is {declared_pieces!r}, "
                            f"expected a positive integer")
        problems.extend(recreation_problems(entry, where))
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


def recreation_problems(entry: dict, where: str | None = None) -> list[str]:
    """Problems with an entry's recreation record (issue #945), in
    plain words. An absent record is no problem — the standing set's
    entries predate the record, and readiness is recreate.py's plan
    judgement, not the contract's. A present record must be complete:
    the ask verbatim (or None, where the enrolled run recorded none),
    one input row per reference picture in presented order, each
    naming its store path and sha256."""
    where = where or f"entry {entry.get('id')}"
    rec = entry.get("recreation")
    if rec is None:
        return []
    source = entry.get("source") or {}
    if source.get("recipe") or source.get("constructed") == "good-variant":
        return [f"{where}: a construction carries a recreation block — "
                f"its recreation derives from its source"]
    if not isinstance(rec, dict):
        return [f"{where}: recreation is not a mapping"]
    problems: list[str] = []
    for key in ("ask", "inputs", "mesh_source"):
        if key not in rec:
            problems.append(f"{where}: recreation carries no {key}")
    if "ask" in rec and rec["ask"] is not None:
        if not isinstance(rec["ask"], dict):
            problems.append(f"{where}: recreation.ask is not a mapping")
        else:
            for key in ASK_KEYS:
                if key not in rec["ask"]:
                    problems.append(f"{where}: recreation.ask lacks {key}")
    references = entry.get("references")
    if references is None:
        references = ([{"path": entry["reference"]}]
                      if entry.get("reference") else [])
    if "inputs" in rec:
        inputs = rec["inputs"]
        if not isinstance(inputs, list):
            problems.append(f"{where}: recreation.inputs is not a list")
        else:
            named = [row.get("path") if isinstance(row, dict) else None
                     for row in inputs]
            if named != [ref.get("path") for ref in references]:
                problems.append(f"{where}: recreation.inputs do not name the "
                                f"entry's reference pictures in presented order")
            for j, row in enumerate(inputs):
                if not isinstance(row, dict) or not row.get("store"):
                    problems.append(f"{where}: recreation.inputs[{j}] names "
                                    f"no store path")
                elif not row.get("sha256"):
                    problems.append(f"{where}: recreation.inputs[{j}] names "
                                    f"no sha256")
    if ("mesh_source" in rec and rec["mesh_source"] is not None
            and not isinstance(rec["mesh_source"], str)):
        problems.append(f"{where}: recreation.mesh_source is not a path")
    return problems


def recreation_forms_problems(doc: dict) -> list[str]:
    """Problems with a manifest's `recreation_forms` record (issue
    #2829), in plain words. An absent record is no problem — every
    case then stands under byte-identity, the standing behaviour. A
    present record is judged per case: the form must be one the set
    knows, and the tolerance form must state a band for every measure
    (a positive number; a non-negative integer slack for pieces) and
    name the determinism read that earned it."""
    record = doc.get("recreation_forms")
    if record is None:
        return []
    if not isinstance(record, dict):
        return ["recreation_forms is not a mapping"]
    problems: list[str] = []
    for case, row in record.items():
        where = f"recreation_forms {case}"
        if not isinstance(row, dict):
            problems.append(f"{where}: not a mapping")
            continue
        form = row.get("form")
        if form not in RECREATION_FORMS:
            problems.append(f"{where}: form is {form!r}, expected one "
                            f"of {RECREATION_FORMS}")
            continue
        if form != "measures-tolerance":
            continue
        bands = row.get("bands")
        if not isinstance(bands, dict):
            problems.append(f"{where}: the tolerance form states no bands")
            continue
        for key in MEASURES:
            if key not in bands:
                problems.append(f"{where}: bands state no {key} band")
                continue
            band = bands[key]
            if key == "pieces":
                if (not isinstance(band, int) or isinstance(band, bool)
                        or band < 0):
                    problems.append(f"{where}: the pieces band is "
                                    f"{band!r}, expected a non-negative "
                                    f"integer slack")
            elif (not isinstance(band, (int, float))
                    or isinstance(band, bool) or band <= 0):
                problems.append(f"{where}: the {key} band is {band!r}, "
                                f"expected a positive number")
        if not row.get("earned_by"):
            problems.append(f"{where}: the tolerance form names no "
                            f"determinism read that earned it")
    return problems


def recreation_form(doc: dict, entry: dict) -> dict:
    """The recreation form record judging an entry: the manifest's
    `recreation_forms` row for the entry's workflow case, or the
    byte-identity default — a case with no determinism read stands
    under byte-identity until one is earned (issue #2829)."""
    case = (entry.get("source") or {}).get("case")
    row = (doc.get("recreation_forms") or {}).get(case) or {}
    return {"case": case, "form": row.get("form") or "byte-identity",
            "bands": row.get("bands"), "earned_by": row.get("earned_by")}


def _band_read(key: str, enrolled, read, band) -> tuple[bool, str]:
    """One measure against its band: (within, the read in words).
    verts and faces read relative to the enrolled measure;
    largest_share absolute; pieces a count slack."""
    if key in RELATIVE_BANDS:
        label = f"±{band * 100:g}%"
        if enrolled in (None, 0):
            return read == enrolled, label
        return abs(read - enrolled) <= abs(enrolled) * band, label
    if key == "pieces":
        return abs(read - enrolled) <= band, f"slack {band}"
    label = f"±{band:g}"
    if enrolled is None:
        return read is None, label
    if read is None:
        return False, label
    return abs(read - enrolled) <= band, label


def recreation_verdict(doc: dict, entry: dict, sha256: str,
                       measures: dict) -> dict:
    """Judge one entry's recreation: the candidate mesh's sha256 and
    recomputed measures against the enrolment, under the form the
    manifest's record states for the entry's case (issue #2829).
    Under byte-identity the sha and every measure are held exact.
    Under measures-tolerance the sha is read and reported but not
    held, and each measure is read against its band. The verdict
    record names the form that judged it and carries every measure's
    read, pass or fail."""
    form = recreation_form(doc, entry)
    enrolled = entry.get("enrolment") or {}
    verdict: dict = {"id": entry.get("id"), "form": form["form"],
                     "case": form["case"], "passed": True,
                     "sha256": sha256,
                     "enrolled_sha256": entry.get("sha256"),
                     "sha_held": form["form"] == "byte-identity",
                     "measures": {}, "problems": []}
    if verdict["sha_held"] and sha256 != entry.get("sha256"):
        verdict["passed"] = False
        verdict["problems"].append(
            f"sha256 moved ({sha256[:12]}… != "
            f"{(entry.get('sha256') or '')[:12]}…) — the file is not "
            f"the enrolled mesh")
    bands = form["bands"] or {}
    for key in MEASURES:
        want = enrolled.get(key)
        read = measures.get(key)
        if form["form"] == "measures-tolerance":
            within, label = _band_read(key, want, read, bands.get(key))
        else:
            within, label = read == want, "exact"
        verdict["measures"][key] = {"enrolled": want, "read": read,
                                    "band": label, "within": within}
        if not within:
            verdict["passed"] = False
            verdict["problems"].append(
                f"{key} reads {read!r} against enrolled {want!r} "
                f"(band {label}) — outside the form's band"
                if form["form"] == "measures-tolerance" else
                f"{key} reads {read!r} now, manifest says {want!r} — stale")
    return verdict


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
