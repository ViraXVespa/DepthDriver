"""The pin-compat discipline (issue #1672): what a schema pin owes the
stores already on the machine.

A pin tightens a shipped schema (schemas/*.json) against store files
that were written under the old shape. #1417 pinned lists values to
arrays of strings — correctly, per its rationale — but a live game
store carried a map-shaped `skills:` list the old schema accepted, so
the pin converted a running studio into a non-starting one at the next
deploy, with no migration, no compat check and no warning at pin time.

Two halves live here:

- `run_pin_compat` runs the shipped schemas over the stores on this
  machine — the read a pin owes before it is called landed. It answers
  the startup question exactly: the load problems the studio gates its
  start on, plus every subject record swept against the published
  subject schema. Repo-side catalogs are not a store's to fail, so
  they are not part of the read (that is `run_check`'s composition).
- `rewrite_dict_lists` is the named rewrite the lists pin ships with:
  a map-shaped list (key to display name) becomes the array of its
  keys. DD's consumers read key arrays; the display names were never
  read from this file (the game's own code carries its names), which
  is the only reason the rewrite is safe to offer — and the report
  line says the names are dropped, so the cost is never silent.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from depthdriver import yamlio
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.core.subjectschema import subject_schema_problems


def schema_problems(game) -> list[str]:
    """The problems the shipped schemas name in one store's own files:
    the load problems (the read `dd studio` gates its start on) plus
    the subject records swept against the published subject schema."""
    out = list(game.problems)
    try:
        store = Store(game, Layout.real(game))
    except ValueError as exc:
        out.append(str(exc))
        return out
    out += subject_schema_problems(store)
    return out


def run_pin_compat(roots: list[Path]) -> dict:
    """The pin-compat read over the given store roots, as data: one row
    per store with its schema problems, in the order given. A root that
    is not a game folder reads as a store with that problem named —
    `load_game` collects content problems instead of raising, so the
    sweep never dies on the first bad store."""
    stores = []
    for root in roots:
        root = Path(root)
        game = load_game(root)
        problems = schema_problems(game)
        stores.append({"name": game.name, "root": str(game.root),
                       "problems": problems, "ok": not problems})
    return {"stores": stores, "ok": all(s["ok"] for s in stores)}


def rewrite_dict_lists(game) -> list[str]:
    """Rewrite map-shaped lists in the game's lists.yaml as arrays of
    their keys (the #1417 pin's old shape), returning the report lines.
    Array-shaped lists are untouched, and a file with nothing to
    rewrite is not rewritten — comments and all."""
    path = game.content / "lists.yaml"
    if not path.is_file():
        return []
    try:
        raw = yamlio.load(path)
    except (OSError, yaml.YAMLError) as exc:
        return [f"lists.yaml: could not be read ({exc}); not rewritten"]
    if not isinstance(raw, dict):
        return []
    lines: list[str] = []
    for key, value in raw.items():
        if key == "schema" or not isinstance(value, dict):
            continue
        raw[key] = list(value)
        lines.append(f"lists.yaml: {key} was a map of {len(value)} names; rewrote it as the "
                     f"array of its keys (the map's values are dropped — dd reads the keys, "
                     f"and the game's own code carries its names)")
    if lines:
        path.write_text(yamlio.dumps(raw), encoding="utf-8")
    return lines
