"""Kept benchmark outputs: where a batch's pictures live and how readers
find them again. Every result picture a batch produced is kept (unlike
the smoke store's two slots) because side-by-side comparison is the
point; a batch directory is the unit of retention.

References are paths relative to the store's home:
benchmark-artifacts/<batch>/<setup>/<task>/<file>. A folder deleted by
hand is a normal state — readers show a note, not a broken picture.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode

from . import store as store_mod

ROOT_NAME = "benchmark-artifacts"


def _parts(ref: dict) -> list[str] | None:
    parts = str((ref or {}).get("path") or "").split("/")
    if len(parts) != 5 or parts[0] != ROOT_NAME or ".." in parts:
        return None
    return parts


def locate(ref: dict, store_file: Path | None = None) -> Path | None:
    """The file a reference points at, or None when it is gone (or the
    reference is not one of ours)."""
    parts = _parts(ref)
    if parts is None:
        return None
    base = store_mod.artifacts_root(store_file).resolve()
    home = (store_file or store_mod.store_path()).parent
    path = home.joinpath(*parts).resolve()
    if base not in path.parents:
        return None
    return path if path.is_file() else None


def file_url(ref: dict) -> str | None:
    """The studio URL that serves a kept file, built from its reference."""
    parts = _parts(ref)
    if parts is None:
        return None
    return "/api/studio/bench-file?" + urlencode(
        {"batch": parts[1], "setup": parts[2], "task": parts[3], "name": parts[4]})


def resolve(batch: str, setup: str, task: str, name: str,
            store_file: Path | None = None) -> Path:
    """Serve one kept file, named by its parts. Every part is checked: the
    name is a bare file name, and the result stays inside the task's
    folder. Raises ValueError in plain words."""
    for part in (batch, setup, task):
        if not part or part != Path(part).name or part in (".", ".."):
            raise ValueError("bad path part")
    if not name or name != Path(name).name or name in (".", ".."):
        raise ValueError("bad file name")
    base = (store_mod.artifacts_root(store_file) / batch / setup / task).resolve()
    path = (base / name).resolve()
    if base != path.parent or not path.is_file():
        raise ValueError(f"no kept benchmark file {name}")
    return path
