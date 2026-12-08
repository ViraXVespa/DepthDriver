"""Progression flags and compound conditions (`dd.progression/1`).

The authored half of a game's story state, designed in
docs/design/interaction-history.md. A game declares its global
progression flags and its named compound conditions in
`depthdriver/progression.yaml`, beside `relations.yaml`:

- A **flag** is a definition only: a plain mark (set or not set in a
  save) or a stage flag with its stages in order. Which flags are set,
  and at what stage, is save-game state and lives in the game.
- A **condition** is a named tree of checks (all/any/not over flag,
  history and game-key leaves). Content names a condition by key, the
  way a dialog line's `when` or a scene's `trigger` already names a
  key: a key matching a condition id means that condition, any other
  key stays the game's own. The game evaluates the tree at runtime;
  DepthDriver only authors it, validates every reference it makes,
  and carries it in the data export.

The interaction kinds a history leaf can name are declared on the
relation itself (`interactions` in relations.yaml); the game's log of
what has actually happened is likewise the game's, never stored here.
"""
from __future__ import annotations

import copy

from depthdriver import yamlio
from depthdriver.config.load import Game
from depthdriver.config.schema import validate as validate_schema

PROGRESSION_SCHEMA = "dd.progression/1"
PROGRESSION_FILE = "progression.yaml"

_NODE_KEYS = ("all", "any", "not", "flag", "history", "key")
_HISTORY_KEYS = ("rel", "interaction", "from", "to", "times")


def load_progression(game: Game) -> dict:
    """The game's flags and conditions (`dd.progression/1`), or empty lists
    when the game has no file.

    Refuses in plain words when the file is malformed, repeats a flag,
    condition or stage, or is not the progression schema.
    """
    path = game.content / PROGRESSION_FILE
    if not path.is_file():
        return {"schema": PROGRESSION_SCHEMA, "flags": [], "conditions": []}
    doc = yamlio.load(path) or {}
    problems = validate_schema(doc, "progression", PROGRESSION_FILE)
    if problems:
        raise ValueError("; ".join(problems))
    doc.setdefault("flags", [])
    doc.setdefault("conditions", [])
    for kind in ("flags", "conditions"):
        seen: set[str] = set()
        for entry in doc[kind]:
            if entry["id"] in seen:
                raise ValueError(f"progression.yaml: {kind[:-1]} {entry['id']!r} is listed twice")
            seen.add(entry["id"])
    for flag in doc["flags"]:
        stages = flag.get("stages") or []
        if len(set(stages)) != len(stages):
            raise ValueError(f"progression.yaml: flag {flag['id']!r} lists a stage twice")
    return doc


def flag_for(progression: dict, flag_id: str) -> dict | None:
    for flag in progression.get("flags") or []:
        if flag["id"] == flag_id:
            return flag
    return None


def condition_for(progression: dict, condition_id: str) -> dict | None:
    for condition in progression.get("conditions") or []:
        if condition["id"] == condition_id:
            return condition
    return None


def _relation_for(relations: dict, rel_id: str) -> dict | None:
    for rel in relations.get("relations") or []:
        if rel["id"] == rel_id:
            return rel
    return None


# ---- condition validation ------------------------------------------------------

def _check_history(game: Game, leaf: object, where: str, relations: dict,
                   subjects: set[tuple[str, str]] | None) -> None:
    if not isinstance(leaf, dict):
        raise ValueError(f"{where}: a history check is an object naming rel, interaction, from and to")
    missing = [k for k in ("rel", "interaction", "from", "to") if k not in leaf]
    if missing:
        raise ValueError(f"{where}: the history check does not say {', '.join(missing)}")
    unknown = [k for k in leaf if k not in _HISTORY_KEYS]
    if unknown:
        raise ValueError(f"{where}: a history check has no {', '.join(unknown)} "
                         f"(it names rel, interaction, from, to and, when wanted, times)")
    rel = _relation_for(relations, leaf["rel"])
    if rel is None:
        raise ValueError(f"{where}: no relation called {leaf['rel']!r} "
                         f"(declare it in relations.yaml)")
    interactions = rel.get("interactions") or []
    if leaf["interaction"] not in interactions:
        if interactions:
            raise ValueError(f"{where}: relation {leaf['rel']!r} does not record "
                             f"{leaf['interaction']!r} (it records: {', '.join(interactions)})")
        raise ValueError(f"{where}: relation {leaf['rel']!r} records no interactions "
                         f"(declare them under its interactions in relations.yaml)")
    for side, verb in (("from", "starts from"), ("to", "points at")):
        ref = leaf[side]
        if not isinstance(ref, str) or "/" not in ref:
            raise ValueError(f"{where}: history {side} must name a subject as type/id, got {ref!r}")
        type_id, _, subject_id = ref.partition("/")
        if type_id not in game.types:
            raise ValueError(f"{where}: unknown type {type_id!r} in history {side} {ref!r}")
        if subjects is not None and (type_id, subject_id) not in subjects:
            raise ValueError(f"{where}: no subject {ref!r} for the history check to name")
        if type_id not in (rel.get(side) or []):
            raise ValueError(f"{where}: relation {leaf['rel']!r} does not {verb} {type_id} subjects")
    times = leaf.get("times")
    if times is not None and (not isinstance(times, int) or isinstance(times, bool) or times < 1):
        raise ValueError(f"{where}: times must be a whole number of 1 or more, got {times!r}")


def _check_node(game: Game, node: object, where: str, progression: dict,
                relations: dict, subjects: set[tuple[str, str]] | None) -> None:
    if not isinstance(node, dict) or not node:
        raise ValueError(f"{where}: a condition check is one of all, any, not, flag, "
                         f"history or key, got {node!r}")
    shapes = [k for k in _NODE_KEYS if k in node]
    if len(shapes) != 1:
        raise ValueError(f"{where}: a condition check is exactly one of all, any, not, "
                         f"flag, history or key (this one names {', '.join(shapes) or 'none'})")
    shape = shapes[0]
    allowed = {shape} | ({"stage", "at"} if shape == "flag" else set())
    unknown = [k for k in node if k not in allowed]
    if unknown:
        raise ValueError(f"{where}: a {shape} check has no {', '.join(unknown)}")
    if shape in ("all", "any"):
        children = node[shape]
        if not isinstance(children, list) or not children:
            raise ValueError(f"{where}: '{shape}' needs at least one check inside it")
        for i, child in enumerate(children):
            _check_node(game, child, f"{where}, {shape} check {i + 1}",
                        progression, relations, subjects)
    elif shape == "not":
        _check_node(game, node["not"], f"{where}, not", progression, relations, subjects)
    elif shape == "flag":
        flag_id = node["flag"]
        flag = flag_for(progression, flag_id) if isinstance(flag_id, str) else None
        if flag is None:
            raise ValueError(f"{where}: no progression flag called {flag_id!r} "
                             f"(declare it in progression.yaml)")
        stages = flag.get("stages") or []
        if node.get("stage") is not None and node.get("at") is not None:
            raise ValueError(f"{where}: say stage (at or past that stage) or at "
                             f"(exactly that stage) for flag {flag_id!r}, not both")
        for label in ("stage", "at"):
            wanted = node.get(label)
            if wanted is None:
                continue
            if not stages:
                raise ValueError(f"{where}: flag {flag_id!r} is a plain flag with no "
                                 f"stages — check it as {{flag: {flag_id}}} on its own")
            if wanted not in stages:
                raise ValueError(f"{where}: flag {flag_id!r} has no stage {wanted!r} "
                                 f"(its stages are: {', '.join(stages)})")
    elif shape == "history":
        _check_history(game, node["history"], where, relations, subjects)
    elif shape == "key":
        key = node["key"]
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"{where}: a key check names a key the game resolves, got {key!r}")
        if condition_for(progression, key) is not None:
            raise ValueError(f"{where}: {key!r} is a condition defined in progression.yaml — "
                             f"conditions cannot build on other conditions; write its "
                             f"checks here, or name a key only the game knows")


def check_condition(game: Game, definition: dict, progression: dict, relations: dict,
                    subjects: set[tuple[str, str]] | None = None) -> None:
    """Validate one condition definition (its `id` plus its check tree).

    Every reference must resolve: flags and their stages, relations and
    the interactions they record, the types at a history check's ends —
    and, when `subjects` (a set of (type, id) pairs) is given, the
    subjects themselves. Raises ValueError in plain words at the first
    problem; nothing is written by checking.
    """
    if not isinstance(definition, dict) or not definition.get("id"):
        raise ValueError("a condition is an object with an id and one check tree")
    where = f"condition {definition['id']!r}"
    node = {k: v for k, v in definition.items() if k != "id"}
    if not node:
        raise ValueError(f"{where}: it has no checks — say what must hold for it to be true")
    _check_node(game, node, where, progression, relations, subjects)


def progression_problems(store) -> list[str]:
    """Plain-words problems with the game's progression file, for `dd check`.

    The file's own shape is reported by the loader (run_check loads it
    directly, like relations); this checks what only the store can: that
    every condition's references resolve, subjects included. A game whose
    catalogs do not load has those problems already and gets none here.
    """
    from depthdriver.data import load_relations

    game = store.game
    try:
        progression = load_progression(game)
        relations = load_relations(game)
    except ValueError:
        return []
    subjects = {(entry["type"], entry["id"]) for entry in store.list_subjects()}
    out: list[str] = []
    for definition in progression["conditions"]:
        try:
            check_condition(game, definition, progression, relations, subjects)
        except ValueError as exc:
            out.append(str(exc))
    return out


def export_progression(store) -> dict:
    """The flags, conditions and relations the data export carries.

    The definitions as authored, deep-copied. Condition trees are
    validated as they are gathered (catalog references and types; a
    subject a history check names is `dd check`'s to refuse, since the
    export must still be writable for a game mid-edit) so a malformed
    condition never reaches the game's reader silently.
    """
    from depthdriver.data import load_relations

    game = store.game
    progression = load_progression(game)
    relations = load_relations(game)
    for definition in progression["conditions"]:
        check_condition(game, definition, progression, relations)
    return {"flags": copy.deepcopy(progression["flags"]),
            "conditions": copy.deepcopy(progression["conditions"]),
            "relations": copy.deepcopy(relations.get("relations") or [])}
