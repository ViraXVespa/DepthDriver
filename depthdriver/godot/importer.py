"""Bring a project's export and approved files into a Godot project (issue #3068).

`dd godot import --project GAME --into GODOT` writes one folder, `dd_content/`
by default:

    export/                 the export folder, as the send wrote it
    art/<type>/<id>/        the subject's approved files, under the names the
                            export's `art` rows give, plus `front.png`, the
                            stage picture the testbed reads

Re-running replaces the files this command wrote before and removes the ones
the export no longer names. Other files in the folder are left alone.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

DEFAULT_DEST = "dd_content"
MANIFEST = ".dd-content.json"
SCHEMA = "dd.godot-content/1"
# Steps whose pictures show the whole subject, preferred for the stage picture.
BODY_STEPS = ("model", "body", "description", "art", "skin", "piece", "overview")


def stage_picture(rows: list[dict]) -> dict | None:
    """The row that stands for the subject on a stage: the newest picture of
    its first body-like step, else its newest picture."""
    pictures = [r for r in rows if r.get("kind") == "picture" and r.get("cmd") not in
                ("cutout", "keyframes", "normal-map", "material-maps", "overlay", "preview")]
    for step in BODY_STEPS:
        mine = [r for r in pictures if r.get("step") == step]
        if mine:
            return mine[-1]
    return pictures[-1] if pictures else None


def _to_wav(src: Path, target: Path) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return False
    done = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src), str(target)],
                          capture_output=True, check=False)
    return done.returncode == 0


def import_content(export_dir: Path, subjects_dir: Path, into: Path, dest_name: str = DEFAULT_DEST) -> dict:
    from depthdriver.godot.trial import _copy_picture

    into = Path(into)
    export_dir = Path(export_dir)
    subjects_dir = Path(subjects_dir)
    if not (into / "project.godot").is_file():
        raise ValueError(f"{into} is not a Godot project: it has no project.godot")
    index_path = export_dir / "index.json"
    if not index_path.is_file():
        raise ValueError("nothing is exported yet — send a subject to the project first")
    dest = into / dest_name
    dest.mkdir(parents=True, exist_ok=True)
    manifest = dest / MANIFEST
    before = set(json.loads(manifest.read_text(encoding="utf-8")).get("files") or []) \
        if manifest.is_file() else set()
    written: list[str] = []
    notes: list[str] = []

    def put(src: Path, rel: str, picture: bool = False) -> None:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if picture:
            _copy_picture(src, target)
        else:
            shutil.copyfile(src, target)
        written.append(rel)

    put(index_path, "export/index.json")
    put(export_dir / "data.json", "export/data.json")
    subjects = []
    for row in json.loads(index_path.read_text(encoding="utf-8")).get("subjects") or []:
        kind, sid = row["type"], row["id"]
        doc_path = export_dir / kind / f"{sid}.json"
        put(doc_path, f"export/{kind}/{sid}.json")
        subjects.append(sid)
        rows = json.loads(doc_path.read_text(encoding="utf-8")).get("art") or []
        folder = subjects_dir / kind / sid
        present = []
        for art in rows:
            src = folder / art["file"]
            if not src.is_file():
                notes.append(f"{sid}: {art['file']} is named in the export but is gone")
                continue
            if src.suffix.lower() == ".flac":
                # Godot imports no FLAC, so the sound lands as a WAV of the same stem.
                rel = f"art/{kind}/{sid}/{src.stem}.wav"
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                if not _to_wav(src, dest / rel):
                    notes.append(f"{sid}: {art['file']} could not be turned into a WAV (is ffmpeg installed?)")
                    continue
                written.append(rel)
            else:
                put(src, f"art/{kind}/{sid}/{art['file']}")
            present.append(art)
        stage = stage_picture(present)
        if stage is not None and stage["file"] != "front.png":
            put(folder / stage["file"], f"art/{kind}/{sid}/front.png", picture=True)
    for rel in sorted(before - set(written)):
        (dest / rel).unlink(missing_ok=True)
    manifest.write_text(json.dumps({"schema": SCHEMA, "files": sorted(written)}, indent=1) + "\n",
                        encoding="utf-8")
    return {"dest": str(dest), "subjects": subjects, "files": written, "notes": notes}
