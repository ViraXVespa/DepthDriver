"""Every subject record against the published subject schema.

`Store.validate()` is the write path's law and it is game-aware — it
knows the game's types, facets and steps — but the published schema
(schemas/subject.schema.json) is the shape exports and external
consumers trust, and until #927 nothing validated a record against
it: the two could drift apart silently. This sweep is the check
surface's half of the fix; `dd check` (core/check.py) runs it over
every record in the store.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from depthdriver.config.schema import validate

if TYPE_CHECKING:
    from depthdriver.core.store import Store


def subject_schema_problems(store: "Store") -> list[str]:
    """Each record's breaks with the published subject schema, named
    with its subject. Records are read as written, so a record that
    breaks the published shape is named here even though it loads.
    The schema is the structural floor, not the whole law: a blank
    name, an empty link rel or an undeclared type stays
    `Store.validate()`'s to refuse, and this sweep does not repeat
    those."""
    out: list[str] = []
    for entry in store.list_subjects():
        try:
            doc = store.load_raw(entry["id"])
        except (ValueError, OSError):
            continue
        where = f"{doc.get('type') or entry.get('type')}/{doc.get('id') or entry['id']}"
        for p in validate(doc, "subject", where):
            out.append(p)
    return out
