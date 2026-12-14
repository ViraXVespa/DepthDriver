"""Kept smoke outputs: the artifacts a verdict was based on, kept beside the
ledger so a person can look at them after the sweep's scratch game is gone.

A sweep runs in a scratch game that the next sweep rebuilds, so without this
the pictures, meshes and sounds a case was judged on would vanish — the
ledger would say "saturation 0.421, seam worst 1.75" with nothing left to
eyeball. Instead, each run's judged outputs are copied here, keyed by case:

    smoke-artifacts/<case-key>/latest/    the most recent run's outputs
    smoke-artifacts/<case-key>/failing/   the most recent failing run's outputs

Retention is deliberately small — a case keeps at most those two runs:

- `latest` is replaced by every run that produced output.
- `failing` is replaced by a failing run, and removed when a pass
  supersedes it. An unjudged run neither supersedes nor is kept as one:
  the failing outputs stay until a pass says the rigging works again.
- A run that produced nothing replaces nothing: its ledger entry records
  no artifacts, and whatever was kept before stays on disk, still
  referenced by the failing slot if it was there.

Ledger entries reference kept files by a path relative to the ledger's
home (`smoke-artifacts/<case-key>/<slot>/<name>`), never an absolute path,
so the references stay meaningful wherever the ledger is read.

The same store keeps what a run was GIVEN, under the same retention rule:

    smoke-artifacts/<case-key>/inputs/          the most recent run's inputs
    smoke-artifacts/<case-key>/failing-inputs/  the kept failing run's inputs

A verdict can only be judged against what the model was sent — the card an
edit rewrote, the guide a redraw had to follow — so the media a run
consumed is copied here too (the fixtures live in the sweep's scratch area
and an action's pictures in its scratch game; neither would survive).
Each kept input carries its `role`: the plain words for what the file was
to the run.

The store also keeps, per case, the picture a VL review was SENT —
the composed sheet or the single panel — under the `review` slot:

    smoke-artifacts/<case-key>/review/   the freshest review's packet picture

A judgement can only be judged against what the reviewer saw, and the
sheet is composed in the review phase's scratch, which the phase
deletes when it ends; without this the packet the model received
would vanish the moment the review was recorded (issue #1693).
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from urllib.parse import urlencode

from . import ledger as ledger_mod

SLOTS = ("latest", "failing", "inputs", "failing-inputs", "review")
ROOT_NAME = "smoke-artifacts"

_KINDS = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".gif": "image",
          ".glb": "mesh",
          ".wav": "sound", ".mp3": "sound", ".flac": "sound", ".ogg": "sound",
          ".mp4": "video", ".webm": "video", ".mov": "video",
          ".txt": "text"}


def home(ledger_file: Path | None = None) -> Path:
    """The ledger's home: kept outputs live beside the ledger they belong to."""
    return (ledger_file or ledger_mod.ledger_path()).parent


def root(ledger_file: Path | None = None) -> Path:
    return home(ledger_file) / ROOT_NAME


def case_key(case_id: str) -> str:
    """A case id as a folder name: `workflow:klein-base-4b` becomes
    `workflow--klein-base-4b`. Anything outside the id alphabet becomes a dash.
    `.` and `..` would step out of the store, so they fall back to `case`,
    the same default an empty result already uses. `..-x` is one component
    and stays."""
    key = re.sub(r"[^a-z0-9._-]+", "-", case_id.replace(":", "--").lower()).strip("-")
    if key in ("", ".", ".."):
        return "case"
    return key


def kind_of(name: str) -> str:
    return _KINDS.get(Path(name).suffix.lower(), "file")


def _fill(dest: Path, files: list[Path]) -> list[str]:
    """Replace one slot folder with copies of `files`; returns the kept names.
    Copies go to a staging folder first, so a copy that dies halfway never
    leaves the slot holding half of one run and half of the last."""
    staging = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    names: list[str] = []
    for src in files:
        name = src.name
        if name in names:
            stem, suffix = Path(name).stem, Path(name).suffix
            n = 2
            while f"{stem}-{n}{suffix}" in names:
                n += 1
            name = f"{stem}-{n}{suffix}"
        shutil.copy2(src, staging / name)
        names.append(name)
    shutil.rmtree(dest, ignore_errors=True)
    staging.replace(dest)
    return names


def _refs(key: str, slot: str, names: list[str]) -> list[dict]:
    return [{"name": n, "kind": kind_of(n), "slot": slot,
             "path": f"{ROOT_NAME}/{key}/{slot}/{n}"} for n in names]


def keep(case_id: str, sources, verdict: str, prev_entry: dict | None, *,
         at: str, ledger_file: Path | None = None) -> dict:
    """Keep one run's outputs and say what the new ledger entry carries:
    {"artifacts": [...], "fail_artifacts": [...], "fail_at": ...}.

    `sources` are the files the verdict was based on (they live in the
    sweep's scratch game and would not survive it). `prev_entry` is the
    case's ledger entry before this run, so a kept failure can be carried
    across runs that do not supersede it."""
    prev = prev_entry or {}
    carried = {"artifacts": [], "fail_artifacts": list(prev.get("fail_artifacts") or []),
               "fail_at": prev.get("fail_at")}
    files = [Path(s) for s in sources if s and Path(s).is_file()]
    if not files:
        return carried
    base = root(ledger_file)
    key = case_key(case_id)
    out = dict(carried)
    out["artifacts"] = _refs(key, "latest", _fill(base / key / "latest", files))
    if verdict == "fail":
        out["fail_artifacts"] = _refs(key, "failing", _fill(base / key / "failing", files))
        out["fail_at"] = at
    elif verdict == "pass":
        shutil.rmtree(base / key / "failing", ignore_errors=True)
        out["fail_artifacts"] = []
        out["fail_at"] = None
    return out


def _fill_labelled(dest: Path, labelled: list) -> list[dict]:
    """Replace one slot folder with copies of (role, file) pairs; returns
    the references, each carrying its role. Staged like _fill, so a copy
    that dies halfway never leaves the slot holding half of one run."""
    staging = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    names: list[str] = []
    kept: list[tuple[str, str]] = []
    for role, src in labelled:
        name = src.name
        if name in names:
            stem, suffix = Path(name).stem, Path(name).suffix
            n = 2
            while f"{stem}-{n}{suffix}" in names:
                n += 1
            name = f"{stem}-{n}{suffix}"
        shutil.copy2(src, staging / name)
        names.append(name)
        kept.append((str(role), name))
    shutil.rmtree(dest, ignore_errors=True)
    staging.replace(dest)
    key, slot = dest.parent.name, dest.name
    return [{"name": name, "kind": kind_of(name), "slot": slot,
             "path": f"{ROOT_NAME}/{key}/{slot}/{name}", "role": role}
            for role, name in kept]


def keep_inputs(case_id: str, sources, verdict: str, prev_entry: dict | None, *,
                ledger_file: Path | None = None) -> dict:
    """Keep one run's input media and say what the new ledger entry carries:
    {"inputs": [...], "fail_inputs": [...]} — the reference media the run
    was given, kept under the same rule as its outputs (see keep): the
    latest run's inputs are replaced by every run that was fed, a failing
    run's inputs are kept until a pass supersedes them, and a run that
    judged nothing leaves the kept failing inputs in place.

    `sources` is a list of (role, file) pairs — what the run actually
    consumed, in the order it was fed — or None when the run never got to
    feeding (it was interrupted): then the previous entry's inputs are
    carried, exactly as a run that made nothing carries its outputs.
    A run that was fed nothing records an empty list: recorded, honestly,
    as no inputs — a different thing from an entry with no `inputs` key
    at all, which predates input recording and says nothing."""
    prev = prev_entry or {}
    carried = {"inputs": list(prev.get("inputs") or []),
               "fail_inputs": list(prev.get("fail_inputs") or [])}
    if sources is None:
        return carried
    base = root(ledger_file)
    key = case_key(case_id)
    labelled = [(role, Path(p)) for role, p in sources if p and Path(p).is_file()]
    out = dict(carried)
    if labelled:
        out["inputs"] = _fill_labelled(base / key / "inputs", labelled)
    else:
        shutil.rmtree(base / key / "inputs", ignore_errors=True)
        out["inputs"] = []
    if verdict == "fail":
        if labelled:
            out["fail_inputs"] = _fill_labelled(base / key / "failing-inputs", labelled)
        # A failing run that was fed nothing judged no new inputs. The kept
        # failing inputs stay until a pass supersedes them; `out` already
        # carries the previous entry's list.
    elif verdict == "pass":
        shutil.rmtree(base / key / "failing-inputs", ignore_errors=True)
        out["fail_inputs"] = []
    return out


def keep_review_sheet(case_id: str, source, *, ledger_file: Path | None = None) -> dict | None:
    """Keep the exact picture one VL review was sent — the composed
    sheet, or the single panel when the packet was one picture — in
    the case's `review` slot, and return its artifact reference. The
    review phase composes the sheet in its own scratch and deletes
    the scratch when it ends, so this copy is the only one that
    survives for the person judging the judgement (issue #1693). One
    picture per case: a fresh review replaces the last review's
    sheet, the way the entry's review record is the freshest review.
    Returns None when the picture is already gone."""
    if not source or not Path(source).is_file():
        return None
    key = case_key(case_id)
    names = _fill(root(ledger_file) / key / "review", [Path(source)])
    return _refs(key, "review", names)[0]


def locate(ref: dict, ledger_file: Path | None = None) -> Path | None:
    """The file a ledger artifact reference points at, or None when it is
    gone (or the reference is not one of ours). Gone is a normal state — a
    person may clean the folder by hand — and readers degrade to a note."""
    parts = str((ref or {}).get("path") or "").split("/")
    if len(parts) != 4 or parts[0] != ROOT_NAME or ".." in parts:
        return None
    base = root(ledger_file).resolve()
    path = (home(ledger_file) / "/".join(parts)).resolve()
    if base not in path.parents:
        return None
    return path if path.is_file() else None


def file_url(ref: dict) -> str | None:
    """The studio URL that serves a kept file, built from its reference."""
    parts = str((ref or {}).get("path") or "").split("/")
    if len(parts) != 4 or parts[0] != ROOT_NAME:
        return None
    return "/api/studio/smoke-file?" + urlencode({"case": parts[1], "slot": parts[2], "name": parts[3]})


PREVIEW_DIR = "preview-cache"


def preview_file_url(ref: dict) -> str | None:
    """The studio URL that serves a kept mesh's preview-grade copy (see
    depthdriver.mesh.preview), built from its reference. Only meshes
    have previews; anything else gets None."""
    if (ref or {}).get("kind") != "mesh":
        return None
    parts = str((ref or {}).get("path") or "").split("/")
    if len(parts) != 4 or parts[0] != ROOT_NAME:
        return None
    return "/api/studio/smoke-preview?" + urlencode({"case": parts[1], "slot": parts[2], "name": parts[3]})


def _check_key(key: str) -> None:
    """A caller-named case key, checked as a bare folder name — the bench
    store checks every one of its path parts this way, and the smoke
    store's key is the one part its callers control outright (it arrives
    as a query parameter). A key carrying a separator, a step out, or an
    absolute path is refused before any path is built from it."""
    if not key or key != Path(key).name or key in (".", ".."):
        raise ValueError("bad path part")


def preview_cache_path(key: str, slot: str, name: str, fingerprint: str,
                       ledger_file: Path | None = None) -> Path:
    """Where a kept mesh's preview copy is cached: beside the kept store,
    under its case and slot, named for the source file and the
    fingerprint of the source it was built from — a replaced run's
    preview never serves for its successor. The parts are checked the
    way resolve() checks them: this path is WRITTEN to, so a key that
    stepped out of the store would put the copy outside it."""
    _check_key(key)
    if slot not in SLOTS:
        raise ValueError(f"no smoke slot {slot!r}")
    if not name or name != Path(name).name or name in (".", ".."):
        raise ValueError("bad file name")
    return root(ledger_file) / PREVIEW_DIR / key / slot / f"{Path(name).stem}.{fingerprint}.glb"


def resolve(key: str, slot: str, name: str, ledger_file: Path | None = None) -> Path:
    """Serve one kept file, named by its parts. Every part is checked: the
    key is a bare folder name, the slot is one of ours, the name is a bare
    file name, and the result stays inside the case's slot folder.
    Raises ValueError in plain words."""
    _check_key(key)
    if slot not in SLOTS:
        raise ValueError(f"no smoke slot {slot!r}")
    if not name or name != Path(name).name or name in (".", ".."):
        raise ValueError("bad file name")
    path = (root(ledger_file) / key / slot / name).resolve()
    base = (root(ledger_file) / key / slot).resolve()
    if base != path.parent or not path.is_file():
        raise ValueError(f"no kept smoke file {name}")
    return path
