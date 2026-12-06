"""Brick records: the reusable step building blocks (schema dd.bricks/1).

Bricks are not built yet — no loader reads brick files today. This module is
the naming contract the loader will use when it lands, and the alias that
keeps old records loading: the old working spelling was `subflow` (schema
dd.subflow/1, record key `blocks:`), renamed to `bricks` (schema dd.bricks/1,
record key `bricks:`) in the bricks-rename change. A file written under the
old spelling loads and behaves as the new name.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver import yamlio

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


def normalize_brick_refs(record: object) -> dict:
    """Move a subject record's per-brick pins from `blocks:` to `bricks:`.

    A subject record keeps which brick version each included brick started
    with, so an upgrade can flag it. Old records pin under `blocks:`; they
    load as `bricks:`.
    """
    if not isinstance(record, dict):
        raise ValueError("a subject record must be a mapping")
    return _rename_key(record, OLD_KEY, KEY)
