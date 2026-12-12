"""Brick records: the reusable step building blocks (schema dd.bricks/1).

The registry lists brick files — in the game under `depthdriver/bricks/<id>/`
(found first) and in-repo under `bricks/<id>/` — and one file loads through
`load_brick`. The old working spelling was `subflow` (schema dd.subflow/1,
record key `blocks:`), renamed to `bricks` (schema dd.bricks/1, record key
`bricks:`) in the bricks-rename change. A file written under the old spelling
loads and behaves as the new name. `resolve_brick` loads one brick in full
for a type's `include:` line; the expansion itself lives with type loading
(`depthdriver/config/load.py`), where the params resolve.
"""
from __future__ import annotations

from pathlib import Path

import yaml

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
    """Load a brick file from disk and return it in the new spelling.

    A file that is not valid YAML is a ValueError in plain words, the same
    refusal a wrong schema already is, so a list and an include record the
    problem instead of crashing the load.
    """
    path = Path(path)
    try:
        doc = yamlio.load(path)
    except yaml.YAMLError as exc:
        raise ValueError(f"{path.name} is not valid YAML ({exc})") from None
    return normalize_brick(doc)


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
        named = doc.get("id")
        # resolve_brick finds a brick by its folder, then refuses a document
        # id that names something else. Listing that id would offer a brick
        # no include line can load (issue #1280). Leave it out of the list,
        # and out of `seen`, so a real brick of that id can still fill in.
        if named not in (None, "") and str(named) != folder.name:
            broken.append({
                "path": rel,
                "problem": f"the brick inside is called {named!r}, not {folder.name!r}",
            })
            continue
        bid = str(named or folder.name)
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


def _version_key(version: object) -> tuple[int, ...]:
    """A brick version as a comparable key: "1.10.0" over "1.9.0"; junk sorts as 0."""
    out = []
    for part in str(version or "0").split("."):
        digits = "".join(c for c in part if c.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def resolve_brick(game_root: str | Path, ref: object) -> dict:
    """One brick file for an include line, as the full normalized document.

    `ref` is `paperdoll` or `paperdoll@1` (a major-version pin, the newest
    matching version wins). The game's own bricks are found first, then the
    in-repo ones. The document gains `_dir` and `_path` for the folder it came
    from. Refusals are plain words: no brick by that name, no version matching
    the pin, or a file that will not load.
    """
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("an include line names a brick, for example paperdoll@1")
    name, _, pin = ref.strip().partition("@")
    name, pin = name.strip(), pin.strip() or None
    if not name:
        raise ValueError(f"{ref!r} is not a brick name I can use (for example paperdoll@1)")
    game_root = Path(game_root)
    found: list[dict] = []
    errors: list[str] = []
    for root, source in ((game_root / "depthdriver" / "bricks", "game"), (shared("bricks"), "builtin")):
        path = root / name / "brick.yaml"
        if not path.is_file():
            continue
        try:
            doc = load_brick(path)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        if str(doc.get("id") or name) != name:
            errors.append(f"{path}: the brick inside is called {doc.get('id')!r}, not {name!r}")
            continue
        doc["_dir"] = str(path.parent)
        doc["_path"] = str(path)
        doc["_source"] = source
        found.append(doc)
    if not found:
        if errors:
            raise ValueError(errors[0])
        raise ValueError(f"no brick called {name!r} — see the bricks DepthDriver can list")
    matching = [d for d in found if pin is None or str(d.get("version") or "").split(".")[0] == pin]
    if not matching:
        have = ", ".join(f"{d.get('version')} ({d['_source']})" for d in found)
        raise ValueError(f"no version of brick {name!r} matches @{pin} (found {have})")
    matching.sort(key=lambda d: (d["_source"] != "game", tuple(-n for n in _version_key(d.get("version")))))
    return matching[0]


def normalize_brick_refs(record: object) -> dict:
    """Move a subject record's per-brick pins from `blocks:` to `bricks:`.

    A subject record keeps which brick version each included brick started
    with, so an upgrade can flag it. Old records pin under `blocks:`; they
    load as `bricks:`.
    """
    if not isinstance(record, dict):
        raise ValueError("a subject record must be a mapping")
    return _rename_key(record, OLD_KEY, KEY)
