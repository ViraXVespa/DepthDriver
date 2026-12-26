"""Place the portable Godot testbed into a Godot project.

The testbed (depthdriver/godot/testbed/) is a DepthDriver
deliverable; a Godot project does not vendor it by hand. This setup
step copies it — or, with link=True, links it — out of the
DepthDriver tree into the project, as Vira settled (2026-12-07):
the step runs at project setup and again whenever the DepthDriver
pin moves, the project owns the copy, and refreshing is re-running
the step, never hand-editing the copy.

So a re-run is careful in both directions:

- a file the step placed before and nobody touched is updated in
  place when DepthDriver's copy changed, and left alone when it
  did not (the step is idempotent — a second run changes nothing);
- a file placed by a run in the other mode — a link where this run
  places copies, or a copy where this run places links — is
  re-placed in this run's form and reported as updated: matching
  bytes are not enough, because in copy mode the project owns the
  copy, and a leftover link still resolves through the DepthDriver
  install;
- a file that was changed by hand since the step placed it is
  REFUSED: reported in plain words and left exactly as it is,
  unless force=True says replacing it is really wanted;
- a file the testbed no longer ships is removed, under the same
  hand-edit rule;
- files that are not the testbed's (including the .import and
  .uid companions Godot writes beside imported files) are left
  alone and merely noted.

What was placed where is remembered in a manifest,
<dest>/.dd-testbed.json, which is how the next run can tell a
hand edit from an update.

One part of the testbed is not copied from files at all: the
bundled sample's art is drawn by the step (sample_art.py), because
the repo keeps no picture files outside docs/media/ and
demo/files/. Drawn files are copied even in link mode, and are
hashed into the manifest like everything else.

And one shipped file is never copied: a folder's project.godot.
The step always places its folder inside a host Godot project,
where any project.godot under the host's root reads as a nested
project — Godot's import scan ignores the whole folder holding it,
so none of its classes register (issue #1995, measured: the
testbed's own scan project, placed at dd_testbed/project.godot,
kept every testbed class out of the host's class cache and the
preview stage could not parse). The testbed's project.godot is
DepthDriver's repo-side scan project for the warnscan prove
(issue #1622); it stays in this repo, and a copy an older run of
the step placed is removed on refresh like any file the testbed
no longer ships.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from depthdriver import PKG_DIR, __version__

SOURCE = PKG_DIR / "godot" / "testbed"
MANIFEST_NAME = ".dd-testbed.json"
MANIFEST_SCHEMA = "dd.testbed/1"
DEFAULT_DEST = "dd_testbed"
# Godot writes these beside the files it imports; they are the
# engine's companions to a testbed file, not testbed files and not
# hand edits, so the step neither tracks nor reports them.
_COMPANIONS = (".import", ".uid")
# A delivered folder always lands inside a host Godot project, and
# a project.godot inside a host project is a nested project: the
# host's import scan ignores the folder holding it (issue #1995).
# So a source's project file — the testbed's is DepthDriver's own
# scan project for the warnscan prove — never travels, at any depth.
_PROJECT_FILE = "project.godot"


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _source_files(source: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for path in sorted(source.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.name != MANIFEST_NAME \
                and path.name != _PROJECT_FILE:
            out[path.relative_to(source).as_posix()] = path
    return out


def _read_manifest(dest: Path, manifest_name: str = MANIFEST_NAME) -> dict:
    path = dest / manifest_name
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) and isinstance(doc.get("files"), dict) else {}


def _place(src: Path | None, target: Path, data: bytes, link: bool, notes: list[str], rel: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or target.exists():
        target.unlink()
    if link and src is not None:
        try:
            os.symlink(src, target)
            return
        except OSError:
            notes.append(f"could not link {rel} on this machine; copied it instead")
    target.write_bytes(data)


def _in_requested_form(target: Path, src: Path | None, link: bool) -> bool:
    """Whether an existing target is in the form this run places: a link
    to the source in link mode (for files that have a source to link
    to), a plain file in every other case. Bytes alone cannot say —
    reading a link reads the file it points at, so a link left by a
    link-mode run would read as an up-to-date copy, and the manifest
    would record the new mode while the disk kept the old form."""
    if link and src is not None:
        return target.is_symlink() and os.path.realpath(target) == os.path.realpath(src)
    return not target.is_symlink()


def deliver(into: Path, dest_name: str = DEFAULT_DEST, *, link: bool = False,
            force: bool = False, source: Path = SOURCE,
            manifest_name: str = MANIFEST_NAME, manifest_schema: str = MANIFEST_SCHEMA,
            name: str = "the testbed") -> dict:
    """Deliver a shipped folder (the testbed by default) into <into>/<dest_name>
    and report what happened. `name` is the deliverable's own name for the
    report's plain-words lines — a second deliverable sharing this step
    (the trial kit) passes its own, so a missing folder is reported under
    the name of the thing that is actually missing.

    The report's lists hold project-relative paths in plain groups:
    placed, updated, current (already exactly right), removed,
    refused (hand-edited or unknown files the step would not
    overwrite, each with its reason), kept (files that are not the
    deliverable's, left alone) and notes. ok is False when anything was
    refused. A second deliverable sharing the same folder (the trial
    kit beside the testbed) passes its own manifest_name/manifest_schema
    so the two never mistake each other's files for their own.
    """
    into = Path(into)
    if not into.is_dir():
        raise ValueError(f"no such folder: {into} — give the Godot project's folder")
    if not source.is_dir():
        raise ValueError(f"{name} is missing from this DepthDriver install (looked in {source})")
    dest = into / dest_name
    report: dict = {"dest": str(dest), "placed": [], "updated": [], "current": [],
                    "removed": [], "refused": [], "kept": [], "notes": [], "ok": True}
    if not (into / "project.godot").is_file():
        report["notes"].append(f"{into} has no project.godot — it does not look like a Godot "
                               f"project yet; {name} was placed anyway")
    old = _read_manifest(dest, manifest_name).get("files", {})
    files = _source_files(source)
    # rel -> (bytes to place, source path to link to, or None for drawn files)
    entries: dict[str, tuple[bytes, Path | None]] = {
        rel: (src.read_bytes(), src) for rel, src in files.items()}
    if source == SOURCE:
        from depthdriver.godot import sample_art
        for rel, data in sample_art.png_bytes().items():
            entries[rel] = (data, None)
    new_manifest: dict[str, str] = {}
    refused_rels: set[str] = set()
    dest.mkdir(parents=True, exist_ok=True)
    for rel in sorted(entries):
        data, src = entries[rel]
        want = _hash(data)
        target = dest / rel
        if target.is_symlink() or target.is_file():
            have = _hash(target.read_bytes())
            if have == want and _in_requested_form(target, src, link):
                report["current"].append(rel)
                new_manifest[rel] = want
                continue
            placed_before = old.get(rel)
            if placed_before is None and not force:
                report["refused"].append(f"{rel}: a file is already there that this step did not "
                                         f"place, and it differs from {name} — left as it is "
                                         "(--force replaces it)")
                refused_rels.add(rel)
                continue
            if have != placed_before and not force:
                report["refused"].append(f"{rel}: changed by hand since the step placed it — "
                                         "left as it is (refreshing is re-running the step, "
                                         "not editing the copy; --force replaces it)")
                new_manifest[rel] = placed_before
                refused_rels.add(rel)
                continue
            _place(src, target, data, link, report["notes"], rel)
            report["updated"].append(rel)
            new_manifest[rel] = want
        else:
            _place(src, target, data, link, report["notes"], rel)
            report["placed"].append(rel)
            new_manifest[rel] = want
    for rel, was in sorted(old.items()):
        if rel in entries:
            continue
        target = dest / rel
        if not (target.is_symlink() or target.is_file()):
            continue
        if _hash(target.read_bytes()) == was or force:
            target.unlink()
            report["removed"].append(rel)
        else:
            report["refused"].append(f"{rel}: no longer part of {name}, but changed by "
                                     "hand since the step placed it — left as it is "
                                     "(--force removes it)")
            new_manifest[rel] = was
            refused_rels.add(rel)
    if dest.is_dir():
        for path in sorted(dest.rglob("*")):
            if not path.is_file() and not path.is_symlink():
                continue
            rel = path.relative_to(dest).as_posix()
            if rel in entries or rel in new_manifest or rel in refused_rels or rel == manifest_name:
                continue
            if any(rel == f + suffix for f in entries for suffix in _COMPANIONS):
                continue
            report["kept"].append(rel)
    manifest = {"schema": manifest_schema, "dd_version": __version__,
                "mode": "link" if link else "copy", "files": new_manifest}
    (dest / manifest_name).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                                      encoding="utf-8")
    report["ok"] = not report["refused"]
    return report
