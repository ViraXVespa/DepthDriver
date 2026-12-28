"""Type-copy drift: a game's type copies measured against the shipped
starter template (issue #2893).

A game's types are its own — `dd init` copies the starter files and
the header on each says "edit freely". But a copy that is never
compared against the template again can silently predate the
machinery its content is authored against: the isekai store's
story-scene copy stood without the template's whole layer family
(the panels step's environments, placements and lettering tables,
the `film` action, the script step's decisions and options) and
nothing named the absence, because `dd check` judges a game's data
against the game's own copies. This read is the comparison that was
missing. It is a read, never a write: bringing a copy forward stays
a file act on the game, in the open.

**What drift is.** A template declaration the copy does not carry:
a facet (by id), a step (by id), a step's field (by key, or by the
brick it uses), a field's column (by key) or nested field, a step's
action, a field's or column's option. The walk follows the type
grammar (dd.type/1) — facets, steps, fields, columns, actions,
options — and nothing else: a copy's own extra declarations are the
project's and are never named, and the wording of a shared
declaration (its label, help or default) is the project's to edit
and is not measured. A template type with no copy in the game is
named as not carried — a fact, not drift: a game picks its types.
A type the game declares with no shipped template behind it is the
game's own, and is named as such.

**The report** names, per type, every missing declaration in plain
words; `fail` stands when any carried copy has drifted — the form
`dd data refs-drift` keeps for pools.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver import PKG_DIR, yamlio

TEMPLATE_TYPES = PKG_DIR / "templates" / "project" / "depthdriver" / "types"


def _name(item: dict) -> str | None:
    """A declaration's name: its id, its key, or the brick it uses."""
    for key in ("id", "key", "use"):
        value = item.get(key)
        if isinstance(value, str):
            return value
    return None


def _by_name(items) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for item in items or []:
        if isinstance(item, dict):
            name = _name(item)
            if name is not None:
                out[name] = item
    return out


def _field_word(item: dict) -> str:
    """A field's kind of thing, in words: a table, a brick, or a field."""
    if "use" in item:
        return "brick"
    return "table" if item.get("kind") == "table" else "field"


def _missing_fields(template_fields, copy_fields, where: str,
                    out: list[str], item: str) -> None:
    """Name every declaration in one field/column list the copy's
    matching list does not carry, recursing into columns and nested
    fields. `where` names the container in words ("the panels step");
    `item` is the container's word for its members ("field", or
    "column" inside a table)."""
    copies = _by_name(copy_fields)
    for field in template_fields or []:
        if not isinstance(field, dict):
            continue
        name = _name(field)
        if name is None:
            continue
        if name not in copies:
            out.append(f"{where}'s {name} {_field_word(field) if item == 'field' else item}"
                       f" — not in the copy")
            continue
        copy_field = copies[name]
        here = f"{where}'s {name} {_field_word(field) if item == 'field' else item}"
        _missing_fields(field.get("columns"), copy_field.get("columns"),
                        here, out, "column")
        _missing_fields(field.get("fields"), copy_field.get("fields"),
                        here, out, "field")
        for option in field.get("options") or []:
            if option not in (copy_field.get("options") or []):
                out.append(f"{here}'s {option} option — not in the copy")


def _missing_declarations(template: dict, copy: dict) -> list[str]:
    """Every template declaration the copy does not carry, in the
    template's own order: facets, then steps with their fields and
    actions."""
    out: list[str] = []
    copy_facets = _by_name(copy.get("facets"))
    for facet in template.get("facets") or []:
        if not isinstance(facet, dict):
            continue
        name = _name(facet)
        if name is None:
            continue
        if name not in copy_facets:
            out.append(f"the {name} facet — not in the copy")
            continue
        _missing_fields(facet.get("fields"), copy_facets[name].get("fields"),
                        f"the {name} facet", out, "field")
    copy_steps = _by_name(copy.get("steps"))
    for step in template.get("steps") or []:
        if not isinstance(step, dict):
            continue
        name = _name(step)
        if name is None:
            continue
        if name not in copy_steps:
            out.append(f"the {name} step — not in the copy")
            continue
        copy_step = copy_steps[name]
        _missing_fields(step.get("fields"), copy_step.get("fields"),
                        f"the {name} step", out, "field")
        for action in step.get("actions") or []:
            if action not in (copy_step.get("actions") or []):
                out.append(f"the {name} step's {action} action — not in the copy")
    return out


def _read(path: Path) -> dict | None:
    """One type file as a dict, or None when it does not read as one
    (the loaders name unreadable content in their own words; this
    read passes over what it cannot judge)."""
    try:
        doc = yamlio.load(path)
    except Exception:
        return None
    return doc if isinstance(doc, dict) else None


def type_drift(game, template_dir: Path | None = None) -> dict:
    """The drift report over one game's type copies: every shipped
    template type, in id order — carried and holding, carried and
    drifted (each missing declaration named), or not carried — then
    the game's own types, which no template stands behind. A read
    only; nothing is filed or moved."""
    template_dir = template_dir or TEMPLATE_TYPES
    templates: dict[str, dict] = {}
    for path in sorted(template_dir.glob("*.yaml")):
        doc = _read(path)
        if doc is not None and isinstance(doc.get("id"), str):
            templates[doc["id"]] = doc
    copies: dict[str, dict] = {}
    types_dir = game.content / "types"
    if types_dir.is_dir():
        for path in sorted(types_dir.glob("*.yaml")):
            doc = _read(path)
            if doc is not None and isinstance(doc.get("id"), str):
                copies[doc["id"]] = doc
    rows: list[dict] = []
    drifted = 0
    for type_id in sorted(templates):
        if type_id not in copies:
            rows.append({"type": type_id, "carried": False, "own": False,
                         "drift": []})
            continue
        missing = _missing_declarations(templates[type_id], copies[type_id])
        if missing:
            drifted += 1
        rows.append({"type": type_id, "carried": True, "own": False,
                     "drift": missing})
    for type_id in sorted(copies):
        if type_id not in templates:
            rows.append({"type": type_id, "carried": True, "own": True,
                         "drift": []})
    carried = sum(1 for r in rows if r["carried"] and not r["own"])
    if drifted:
        message = (f"{drifted} of {carried} carried type copies have fallen "
                   f"behind the shipped starter template — bringing a copy "
                   f"forward is a file act on the game, in the open")
    else:
        message = "every carried type copy stands at the shipped starter template's form"
    return {"game": game.name, "root": str(game.root), "rows": rows,
            "ok": not drifted, "fail": bool(drifted), "message": message}
