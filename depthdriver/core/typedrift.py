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

**The game's own ground (issue #2993).** A copy can also diverge
from the template in form while standing exactly as its game
intends: the template defers a field's options to a named list the
game's registry does not carry, or carries a word the game's own
systems spell otherwise. Whether such a divergence is drift is not
the template's to say — it is settled by a consumers read, in
DD #2988's form: the living readers of both forms traced, and no
reader breaking on the game's form. A consumers read that settles
a divergence earns it a line in the game's **divergence record**,
`types-divergence.yaml` in the game's content folder, standing
beside its `types`. This measure reads the record beside the
template: a declaration the record covers is read as that game's
ground and is not named as drift; a declaration neither the
template nor the record covers is named as drift, as always. The
record exempts nothing unearned — that is its whole discipline:

- An entry names one declaration (its type, its facet or step, its
  field, its column where the declaration is a column's), the
  template's form and the game's form, and the consumers read that
  earned it, cited as an issue and a comment (`ground: {issue:
  DepthDriver#2988, comment: 8129183327}`). An entry without that
  citation in that form does not stand.
- An entry stands only while what it states still stands: the
  template still carries the form it states, and the copy still
  carries the game's form it states. An entry whose stated forms
  have moved is refused by this read — named in the report's
  `record_refusals`, grounding nothing — never silently honoured
  and never silently dropped.
- The record is written by a file act on the game, in the open,
  on a consumers read's record — the read is the only mint. No
  command in this repo writes it. DD #2941's compatibility read
  consumes it through this measure, as part of its instrument.

Two entry shapes stand. An **options entry** (no `option` key)
grounds a field's or column's whole options declaration: its
`template` is the template's options value as it stands (the
`{list: NAME}` deferral, in the population's cases) and its `game`
is the copy's options list as it stands. An **option entry**
(`option` naming the template's word, `game` naming the game's
word) grounds one word of a list-valued options declaration.

**The report** names, per type, every missing declaration in plain
words, and every grounded declaration beside it with its citation;
`fail` stands when any carried copy has drifted — the form
`dd data refs-drift` keeps for pools.
"""
from __future__ import annotations

import re
from pathlib import Path

from depthdriver import PKG_DIR, yamlio

TEMPLATE_TYPES = PKG_DIR / "templates" / "project" / "depthdriver" / "types"

DIVERGENCE_RECORD = "types-divergence.yaml"
DIVERGENCE_SCHEMA = "dd.divergence/1"

_ISSUE_REF = re.compile(r"^[A-Za-z][A-Za-z0-9-]*#([1-9][0-9]*)$")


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


def _citation(ground: object) -> str | None:
    """A consumers read's citation, in the record's standing form —
    an issue reference and a comment id — or None when what stands
    there is not that form. The citation is the entry's mint: no
    citation in this form, no standing."""
    if not isinstance(ground, dict):
        return None
    issue = ground.get("issue")
    comment = ground.get("comment")
    if not isinstance(issue, str) or not _ISSUE_REF.match(issue):
        return None
    if not isinstance(comment, int) or isinstance(comment, bool) or comment < 1:
        return None
    return f"{issue} comment {comment}"


def _record_entries(game) -> tuple[list[dict], list[str]]:
    """The game's divergence record, read and judged at the door:
    the entries that stand in form, and the refusals — one plain
    line per entry (or for the record whole) that does not stand.
    A game with no record stands as it always has: no entries, no
    refusals. An entry's forms are judged again at its declaration
    during the walk; what is judged here is the entry's shape and
    its citation."""
    path = game.content / DIVERGENCE_RECORD
    if not path.is_file():
        return [], []
    try:
        doc = yamlio.load(path)
    except Exception:
        doc = None
    if not isinstance(doc, dict) or doc.get("schema") != DIVERGENCE_SCHEMA:
        return [], [f"the game's divergence record ({DIVERGENCE_RECORD}) does "
                    f"not read as a {DIVERGENCE_SCHEMA} record — it grounds nothing"]
    raw = doc.get("divergences")
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], [f"the game's divergence record ({DIVERGENCE_RECORD}) "
                    f"carries no divergences list — it grounds nothing"]
    entries: list[dict] = []
    refusals: list[str] = []
    for index, item in enumerate(raw, start=1):
        word = f"the divergence record's entry {index}"
        if not isinstance(item, dict):
            refusals.append(f"{word} is not a record entry — it grounds nothing")
            continue
        type_id = item.get("type")
        if isinstance(type_id, str) and type_id:
            word = f"{word} (type {type_id!r})"
        containers = [k for k in ("step", "facet")
                      if isinstance(item.get(k), str) and item.get(k)]
        field = item.get("field")
        if (not isinstance(type_id, str) or not type_id
                or len(containers) != 1
                or not isinstance(field, str) or not field
                or ("column" in item
                    and (not isinstance(item["column"], str) or not item["column"]))):
            refusals.append(f"{word} does not name its declaration — a type, "
                            f"one facet or step, a field, a column where the "
                            f"declaration is a column's — it grounds nothing")
            continue
        citation = _citation(item.get("ground"))
        if citation is None:
            refusals.append(f"{word} carries no consumers read in the standing "
                            f"citation form (an issue and a comment) — an entry "
                            f"without an earned read does not stand")
            continue
        kind = containers[0]
        address = ((kind, item[kind]), ("field", field))
        if "column" in item:
            address = address + (("column", item["column"]),)
        entry = {"type": type_id, "address": address, "citation": citation}
        if "option" in item:
            if ("template" in item
                    or not isinstance(item["option"], str) or not item["option"]
                    or not isinstance(item.get("game"), str) or not item.get("game")):
                refusals.append(f"{word} is an option entry in neither standing "
                                f"shape — the template's word under `option`, the "
                                f"game's word under `game`, no `template` — it "
                                f"grounds nothing")
                continue
            entry["option"] = item["option"]
            entry["game"] = item["game"]
        else:
            if "template" not in item or not isinstance(item.get("game"), list):
                refusals.append(f"{word} is an options entry in neither standing "
                                f"shape — the template's options under `template`, "
                                f"the game's options list under `game` — it "
                                f"grounds nothing")
                continue
            entry["template"] = item["template"]
            entry["game"] = item["game"]
        entries.append(entry)
    return entries, refusals


def _entries_at(entries: list[dict], address: tuple) -> list[dict]:
    return [e for e in entries if e["address"] == address]


def _check_options(template_field: dict, copy_field: dict, here: str,
                   address: tuple, entries: list[dict],
                   out: list[str], grounded: list[str],
                   refusals: list[str]) -> None:
    """One field's (or column's) options declaration, measured: the
    template's options against the copy's, with the game's divergence
    record read beside the template. A standing entry grounds what
    it covers; an entry at this address whose stated forms no longer
    stand is refused here, in words, and grounds nothing."""
    t_opts = template_field.get("options")
    if t_opts is None:
        return
    c_opts = copy_field.get("options")
    here_entries = _entries_at(entries, address)
    if isinstance(t_opts, dict):
        standing = [e for e in here_entries
                    if "option" not in e and e["template"] == t_opts
                    and e["game"] == c_opts]
        if standing:
            grounded.append(
                f"{here}'s options stand in the game's own form — grounded "
                f"by the game's divergence record ({standing[0]['citation']})")
            return
        for e in here_entries:
            if "option" not in e:
                refusals.append(
                    f"{here}: the divergence record's entry ({e['citation']}) "
                    f"does not stand — the forms it states are not the forms "
                    f"standing here — it grounds nothing")
        for option in t_opts:
            if option not in (c_opts or []):
                out.append(f"{here}'s {option} option — not in the copy")
        return
    if isinstance(t_opts, list):
        for option in t_opts:
            if option in (c_opts or []):
                continue
            standing = [e for e in here_entries
                        if e.get("option") == option and e["game"] in (c_opts or [])]
            if standing:
                grounded.append(
                    f"{here}'s {option} option stands as {standing[0]['game']} "
                    f"in the game's own form — grounded by the game's "
                    f"divergence record ({standing[0]['citation']})")
                continue
            for e in here_entries:
                if e.get("option") == option:
                    refusals.append(
                        f"{here}: the divergence record's entry "
                        f"({e['citation']}) does not stand — the game's word "
                        f"it states, {e['game']}, is not in the copy — it "
                        f"grounds nothing")
            out.append(f"{here}'s {option} option — not in the copy")


def _missing_fields(template_fields, copy_fields, where: str,
                    out: list[str], item: str, address: tuple = (),
                    entries: list[dict] | None = None,
                    grounded: list[str] | None = None,
                    refusals: list[str] | None = None) -> None:
    """Name every declaration in one field/column list the copy's
    matching list does not carry, recursing into columns and nested
    fields. `where` names the container in words ("the panels step");
    `item` is the container's word for its members ("field", or
    "column" inside a table). `address` is the declaration's
    structural address — the (kind, name) path the divergence
    record's entries name — threaded beside the prose."""
    entries = entries if entries is not None else []
    grounded = grounded if grounded is not None else []
    refusals = refusals if refusals is not None else []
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
        field_address = address + ((item, name),)
        _missing_fields(field.get("columns"), copy_field.get("columns"),
                        here, out, "column", field_address,
                        entries, grounded, refusals)
        _missing_fields(field.get("fields"), copy_field.get("fields"),
                        here, out, "field", field_address,
                        entries, grounded, refusals)
        _check_options(field, copy_field, here, field_address,
                       entries, out, grounded, refusals)


def _missing_declarations(template: dict, copy: dict,
                          entries: list[dict] | None = None,
                          grounded: list[str] | None = None,
                          refusals: list[str] | None = None) -> list[str]:
    """Every template declaration the copy does not carry, in the
    template's own order: facets, then steps with their fields and
    actions. Declarations the game's divergence record grounds are
    collected into `grounded`, not returned; entries the record
    carries that no longer stand are collected into `refusals`."""
    entries = entries if entries is not None else []
    grounded = grounded if grounded is not None else []
    refusals = refusals if refusals is not None else []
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
                        f"the {name} facet", out, "field",
                        (("facet", name),), entries, grounded, refusals)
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
                        f"the {name} step", out, "field",
                        (("step", name),), entries, grounded, refusals)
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
    the game's own types, which no template stands behind. The
    game's divergence record stands beside the template in the
    reading: declarations it grounds are named as grounded, with
    their citations, and its refused entries are named in
    `record_refusals`. A read only; nothing is filed or moved."""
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
    entries, refusals = _record_entries(game)
    by_type: dict[str, list[dict]] = {}
    for entry in entries:
        by_type.setdefault(entry["type"], []).append(entry)
    for type_id in sorted(by_type):
        if type_id not in templates or type_id not in copies:
            refusals.append(
                f"the divergence record's entries for type {type_id!r} name a "
                f"type standing in neither ground — no shipped template, or "
                f"no copy in this game — they ground nothing")
    rows: list[dict] = []
    drifted = 0
    grounded_count = 0
    for type_id in sorted(templates):
        if type_id not in copies:
            rows.append({"type": type_id, "carried": False, "own": False,
                         "drift": [], "grounded": []})
            continue
        grounded: list[str] = []
        missing = _missing_declarations(templates[type_id], copies[type_id],
                                        by_type.get(type_id, []),
                                        grounded, refusals)
        if missing:
            drifted += 1
        grounded_count += len(grounded)
        rows.append({"type": type_id, "carried": True, "own": False,
                     "drift": missing, "grounded": grounded})
    for type_id in sorted(copies):
        if type_id not in templates:
            rows.append({"type": type_id, "carried": True, "own": True,
                         "drift": [], "grounded": []})
    carried = sum(1 for r in rows if r["carried"] and not r["own"])
    if drifted:
        message = (f"{drifted} of {carried} carried type copies have fallen "
                   f"behind the shipped starter template — bringing a copy "
                   f"forward is a file act on the game, in the open")
    elif grounded_count:
        message = (f"every carried type copy stands — {grounded_count} "
                   f"declaration(s) in the game's own form, grounded by its "
                   f"divergence record, the rest at the shipped starter "
                   f"template's form")
    else:
        message = "every carried type copy stands at the shipped starter template's form"
    return {"game": game.name, "root": str(game.root), "rows": rows,
            "record_refusals": refusals,
            "ok": not drifted, "fail": bool(drifted), "message": message}
