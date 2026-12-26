"""Delivery targets: the seam one send dispatches on (issue #2313).

The design is design/output-targets.md; this module is the build that
puts it in code. A target is data the send dispatches on. It declares
five things: its name (the id a project's delivery list contains), the
subject types it reads, the sections it reads, an output spec of size,
aspect and format, a writer, and a check that accepts or refuses what
the writer produced. The send (Store.send, in depthdriver/core/store.py)
resolves the project's delivery list against this module's registry
and calls every target in it, in list order.

A target's writer comes in one of two shapes. A per-subject writer
(`write`, with an optional `check` the send runs on what it produced
and an optional `commit` the send runs once the check passes) is
called once per subject; a failure it raises in plain words fails that
target for that subject only — the send names it, leaves the target
out of the subject's sent record, and the send's other targets still
write. A batch writer (`write_batch`, with an optional `prepare` and
`prepare_batch`) builds and validates every subject's product before
anything is written, so a product that breaks its contract refuses
the whole send before any target writes — the preconditions the send
has always kept.

The targets the seam owes today are the Godot subject export and the
plain-files folder, below. The storyboard and clip bundle is not
here: its contents and its name are open questions in the design, and
it joins this registry when they are ruled. The output spec's size
slot stands empty on both targets for the same reason: where
generation sizes live is an open question in the design, the keys stay
in [export] until it is chosen, and the slot exists so a target can
name the size, aspect and format it needs once that home is chosen.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Target:
    """One delivery target, as data the send dispatches on.

    `types` names the subject types the target reads (None: every
    type); `sections` names the sections it reads (None: the send's
    chosen areas, whole). `spec` is the output-spec slot — size,
    aspect, format, each present or absent. Exactly one of `write`
    (per subject) and `write_batch` (the whole batch at once) is set.
    """

    name: str
    types: frozenset | None = None
    sections: tuple | None = None
    spec: dict = field(default_factory=dict)
    prepare: object = None
    prepare_batch: object = None
    write: object = None
    write_batch: object = None
    check: object = None
    commit: object = None

    def areas_for(self, doc: dict, chosen: list[str]) -> list[str] | None:
        """The areas this target reads for one subject, or None when
        the target does not read this subject at all."""
        if self.types is not None and doc["type"] not in self.types:
            return None
        if self.sections is not None:
            return [a for a in chosen if a in self.sections]
        return list(chosen)


def resolve(names: list[str] | None) -> list[Target]:
    """The configured targets for a project's delivery list.

    No list at all (the setting absent) is the Godot target alone —
    the send projects have today. A name the registry does not hold
    is refused in plain words, before anything is written.
    """
    if names is None:
        return [TARGETS["godot"]]
    out = []
    for name in names:
        target = TARGETS.get(name)
        if target is None:
            raise ValueError(f"unknown delivery target {name!r} — the targets that exist are "
                             + ", ".join(sorted(TARGETS)))
        out.append(target)
    return out


# ---- the Godot subject export -------------------------------------------------
# Today's Store.export writer behind the interface: the subject
# document and the export index, built and validated in the store
# (where the machinery already lives) before anything is written.

def _godot_prepare(store, doc, areas, *, bypass_hard, stamp):
    return store._build_export(doc, areas, bypass_hard=bypass_hard, stamp=stamp)


def _godot_prepare_batch(store, items, stamp):
    return store._prepare_export_index(items, stamp)


def _godot_write_batch(store, batch, items, stamp):
    return store._write_export_batch(batch, items, stamp)


GODOT = Target(
    name="godot",
    spec={"size": None, "aspect": None, "format": "json"},
    prepare=_godot_prepare,
    prepare_batch=_godot_prepare_batch,
    write_batch=_godot_write_batch,
)


# ---- plain files ---------------------------------------------------------------
# One folder per subject holding the files the store already has for
# the chosen areas: the standing copies of the subject's approved
# pictures whose step is one of those areas (a picture with no step
# named belongs to no area, and a picture that was not approved does
# not stand for delivery), plus a manifest naming those files. The
# folder is built beside its home and renamed over it only when it is
# complete and its check has passed, so a failed send leaves the
# previous delivery standing whole, or nothing — never a half-written
# folder. The manifest's rows are the travel bundle's shape (path,
# bytes, sha256), adopted from depthdriver/data/travel.py.
#
# Each row also carries the picture's anchors — the registry entry's
# `anchors` object (depthdriver/imaging/anchors.py), verbatim, in the
# JSON form every registry reader already reads — so a delivered
# picture's staging points travel with the delivery instead of
# stopping at the store (issue #2323). The sidecar form is the named
# form: no consumer in the tree reads metadata embedded in a PNG, and
# the delivery's promise is the store's own bytes, hash-named in the
# manifest — embedding would rewrite them. A delivered picture whose
# entry holds no anchors object is named in the manifest's
# `anchors_absent` list: absent is stated in the export record, never
# silently empty. (An anchors object the entry does hold rides as it
# stands, its own per-anchor absences already named inside it, with
# their reasons, by the read that made it.)

PLAIN_FILES_SCHEMA = "dd.plain-files/1"
MANIFEST_NAME = "manifest.json"


def _resolve_file(store, standing: str) -> Path | None:
    """A registered picture's standing copy on disk, or None when the
    store does not have the file. Registered paths are named from the
    game root or from the content folder (both conventions stand in
    the registry), so both roots are tried."""
    for root in (store.game.root, store.game.content):
        path = root / standing
        if path.is_file():
            return path
    return None


def _plain_files_write(store, doc, areas, _prepared, stamp) -> dict:
    from depthdriver.core import pictures as picreg

    home = store.game.content / "deliveries" / doc["type"] / doc["id"]
    staging = home.parent / f".{doc['id']}.partial"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    subject_folder = store.lay.subjects / doc["type"] / doc["id"]
    rows, missing, anchors_absent, seen = [], [], [], {}
    entries = [e for e in picreg.registry(doc).values() if isinstance(e, dict)]
    for entry in sorted(entries, key=lambda e: str(picreg.picture_file(e) or "")):
        if entry.get("state") != "approved" or entry.get("step") not in areas:
            continue
        standing = picreg.picture_file(entry)
        if not standing:
            continue
        src = _resolve_file(store, standing)
        if src is None:
            missing.append(standing)
            continue
        try:
            rel = src.relative_to(subject_folder).as_posix()
        except ValueError:
            rel = src.name
        data = src.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if rel in seen:
            if seen[rel] != digest:
                raise ValueError(f"two of the subject's files for this delivery share the name {rel}")
            continue
        seen[rel] = digest
        dest = staging / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        row = {"path": rel, "bytes": len(data), "sha256": digest}
        anchors = entry.get("anchors")
        if isinstance(anchors, dict):
            row["anchors"] = anchors
        else:
            anchors_absent.append(rel)
        rows.append(row)
    manifest = {"schema": PLAIN_FILES_SCHEMA, "subject": f"{doc['type']}/{doc['id']}",
                "target": "plain-files", "at": stamp, "files": rows, "missing": missing,
                "anchors_absent": anchors_absent}
    (staging / MANIFEST_NAME).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return {"folder": staging, "home": home, "manifest": manifest}


def _plain_files_check(store, doc, areas, outcome) -> None:
    """The target's own check: the manifest names exactly the files in
    the folder — no more, no fewer — and each named file stands with
    the size and hash the manifest states."""
    folder = outcome["folder"]
    try:
        manifest = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("the plain-files delivery has no readable manifest") from None
    rows = manifest.get("files")
    if not isinstance(rows, list):
        raise ValueError("the plain-files manifest names no files")
    named = {row["path"] for row in rows}
    held = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    held.discard(MANIFEST_NAME)
    if named != held:
        raise ValueError("the manifest names " + (", ".join(sorted(named - held)) or "nothing")
                         + " that the folder does not hold, and the folder holds "
                         + (", ".join(sorted(held - named)) or "nothing")
                         + " the manifest does not name")
    for row in rows:
        data = (folder / row["path"]).read_bytes()
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"the file {row['path']} in the folder is not the file the manifest names")


def _plain_files_commit(store, doc, outcome) -> None:
    """Move the checked folder home, whole: the previous delivery is
    removed only now that its replacement stands complete."""
    home, staging = outcome["home"], outcome["folder"]
    if home.exists():
        shutil.rmtree(home)
    staging.rename(home)


PLAIN_FILES = Target(
    name="plain-files",
    spec={"size": None, "aspect": None, "format": None},
    write=_plain_files_write,
    check=_plain_files_check,
    commit=_plain_files_commit,
)


TARGETS = {t.name: t for t in (GODOT, PLAIN_FILES)}
