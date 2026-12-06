"""The generic catalogs DepthDriver ships: actions, workflows, field presets."""
from __future__ import annotations

from functools import lru_cache

from depthdriver import PKG_DIR, shared, yamlio

ACTIONS_FILE = PKG_DIR / "catalog" / "actions.yaml"
FIELDS_FILE = PKG_DIR / "catalog" / "fields.yaml"
WORKFLOWS_FILE = shared("workflows") / "catalog.yaml"


@lru_cache(maxsize=None)
def actions() -> dict:
    return dict(yamlio.load(ACTIONS_FILE)["actions"])  # type: ignore[index]


@lru_cache(maxsize=None)
def presets() -> dict:
    doc = dict(yamlio.load(FIELDS_FILE))  # type: ignore[arg-type]
    doc.pop("schema", None)
    return doc


@lru_cache(maxsize=None)
def workflows() -> list[dict]:
    return list(yamlio.load(WORKFLOWS_FILE)["workflows"])  # type: ignore[index]


def workflow(wid: str) -> dict | None:
    return next((w for w in workflows() if w["id"] == wid), None)


# What one workflow kind makes, in plain words — the words the studio's Verify
# screen, Build page and scenario routes all use for a kind, so a raw kind id
# like "still" never has to reach a screen.
KIND_WORDS = {"still": "Pictures", "edit": "Changing pictures", "multi-ref-still": "Pictures from several references",
              "review": "Checking pictures", "mesh": "3D models", "refine": "Refining 3D", "inpaint": "Masked fixes",
              "tile": "Tiles", "wang-tile": "Tile edges", "frames": "Flat frames", "video": "Video", "audio": "Sound",
              "denoise": "Cleaning pictures"}


def workflow_state(w: dict) -> str:
    """missing: no saved file in the repo yet. Otherwise untested until the game's status file says more (M2)."""
    if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
        return "missing"
    return "untested"
