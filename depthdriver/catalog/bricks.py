"""Brick records: the reusable step building blocks (schema dd.bricks/1).

The registry lists brick files — in the game under `depthdriver/bricks/<id>/`
(found first) and in-repo under `bricks/<id>/` — and one file loads through
`load_brick`. The old working spelling was `subflow` (schema dd.subflow/1,
record key `blocks:`), renamed to `bricks` (schema dd.bricks/1, record key
`bricks:`) in the bricks-rename change. A file written under the old spelling
loads and behaves as the new name. Expanding a type's `include:` lines into
steps is still later work; the list is what the MCP server reads today.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver import shared, yamlio

SCHEMA = "dd.bricks/1"
OLD_SCHEMA = "dd.subflow/1"
KEY = "bricks"
OLD_KEY = "blocks"


def _rename_key(doc: dict, old: str, new: str) -> dict:
    out = dict(doc)
    if old in out and new not in out:
        out[new] = out.pop(old)
    elif old in out:
        out.pop(old)  # the new spelling wins
    return out


def normalize_brick(doc: object) -> dict:
    """Return a loaded brick file in the new spelling.

    Accepts `schema` dd.bricks/1 and, as an alias, dd.subflow/1; accepts the
    per-brick record key `bricks:` and, as an alias, `blocks:`. Anything else
    is refused in plain words.
    """
    if not isinstance(doc, dict):
        raise ValueError("a brick file must be a mapping with schema dd.bricks/1")
    if doc.get("schema") not in (SCHEMA, OLD_SCHEMA):
        raise ValueError(f"unknown brick schema {doc.get('schema')!r} (want dd.bricks/1)")
    out = _rename_key(doc, OLD_KEY, KEY)
    out["schema"] = SCHEMA
    return out


def load_brick(path: str | Path) -> dict:
    """Load a brick file from disk and return it in the new spelling."""
    return normalize_brick(yamlio.load(Path(path)))


def _scan(root: Path, source: str, prefix: str, seen: set, bricks: list, broken: list) -> None:
    """One tier of bricks: every `<dir>/<id>/brick.yaml` under `root`."""
    if not root.is_dir():
        return
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        path = folder / "brick.yaml"
        if not path.is_file():
            continue
        rel = f"{prefix}/{folder.name}/brick.yaml"
        try:
            doc = load_brick(path)
        except (OSError, ValueError) as exc:
            broken.append({"path": rel, "problem": str(exc)})
            continue
        bid = str(doc.get("id") or folder.name)
        if bid in seen:
            continue  # an earlier tier already named this brick; the game is found first
        seen.add(bid)
        bricks.append({
            "id": bid,
            "version": doc.get("version"),
            "label": doc.get("label", ""),
            "about": doc.get("about", ""),
            "source": source,
            "path": rel,
            "steps": [s["id"] for s in doc.get("steps") or []
                      if isinstance(s, dict) and s.get("id")],
        })


def list_bricks(game_root: str | Path) -> dict:
    """Every brick DepthDriver can list, as summaries an agent can read.

    The game's own bricks (`depthdriver/bricks/<id>/brick.yaml`) come first;
    in-repo bricks (`bricks/<id>/brick.yaml`) fill in the ids the game does
    not name. A brick file that will not load is listed under `broken` with
    the reason in plain words, and never breaks the list.
    """
    game_root = Path(game_root)
    bricks: list[dict] = []
    broken: list[dict] = []
    seen: set[str] = set()
    _scan(game_root / "depthdriver" / "bricks", "game", "depthdriver/bricks", seen, bricks, broken)
    _scan(shared("bricks"), "builtin", "bricks", seen, bricks, broken)
    return {"bricks": bricks, "broken": broken}


def normalize_brick_refs(record: object) -> dict:
    """Move a subject record's per-brick pins from `blocks:` to `bricks:`.

    A subject record keeps which brick version each included brick started
    with, so an upgrade can flag it. Old records pin under `blocks:`; they
    load as `bricks:`.
    """
    if not isinstance(record, dict):
        raise ValueError("a subject record must be a mapping")
    return _rename_key(record, OLD_KEY, KEY)
