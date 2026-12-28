"""The sound classes a cue belongs to (issue #2702).

A cue used to be a name and a description and nothing else: no kind of
sound, no length it should run to, no loudness it should sit at. The
classification now stands as data — the table DepthDriver ships
(`depthdriver/catalog/sound_classes.yaml`, read through
`depthdriver.shipcatalog.sound_classes`) — and this module is how the
rest of the house reads it: which class a cue runs under, and what that
class states.

The resolution is stated once, here: a cue runs under the class its own
row names; with none on the row, the class the run was asked for; with
neither, the table's stated default class — so an existing cue, written
before classes existed, migrates under the default rather than standing
classless. A name the table does not carry is refused in plain words:
such a class states no length range and no loudness target, and the
house does not invent them.
"""
from __future__ import annotations

from depthdriver import shipcatalog as catalog


def table() -> dict:
    """The shipped classes, by key, in the table's own order."""
    return catalog.sound_classes()


def keys() -> list[str]:
    return list(table())


def default_key() -> str:
    """The class a cue with no class named stands under (the table marks
    exactly one as the default)."""
    for key, rec in table().items():
        if rec.get("default"):
            return key
    raise ValueError("the sound class table names no default class")


def for_key(key: str) -> dict | None:
    """One class's record, or None when the table does not carry the key."""
    return table().get(key)


def resolve(row: dict | None = None, asked: str | None = None) -> tuple[str, dict]:
    """(key, record) of the class a cue runs under: the row's own class
    first, then the ask's, then the stated default. An unknown name —
    on the row or in the ask — raises ValueError in plain words."""
    named = ""
    if row:
        named = str(row.get("class") or "").strip()
    if not named and asked:
        named = str(asked).strip()
    if not named:
        key = default_key()
        return key, table()[key]
    rec = for_key(named)
    if rec is None:
        raise ValueError(f"the sound class '{named}' is not a class DepthDriver ships — "
                         f"the classes are: {', '.join(keys())}")
    return named, rec


def stated_fields(key: str) -> dict | None:
    """The class's fields in the shape the delivery contract states them
    (issue #2702): the length range, the loudness target, and the
    variation standing. None for a key the table does not carry — the
    game stated that class itself, and no fields are invented for it."""
    rec = for_key(key)
    if rec is None:
        return None
    secs = rec.get("seconds") or {}
    return {"seconds": {"min": secs.get("min"), "max": secs.get("max")},
            "loudness_lufs": rec.get("loudness_lufs"),
            "varied": bool(rec.get("varied"))}
