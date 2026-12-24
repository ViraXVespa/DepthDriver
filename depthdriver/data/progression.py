"""Progression flags and compound conditions (`dd.progression/1`).

The authored half of a game's story state, designed in
docs/design/interaction-history.md. A game declares its global
progression flags and its named compound conditions in
`depthdriver/progression.yaml`, beside `relations.yaml`:

- A **flag** is a definition only: a plain mark (set or not set in a
  save) or a stage flag with its stages in order. Which flags are set,
  and at what stage, is save-game state and lives in the game.
- A **condition** is a named tree of checks (all/any/not over flag,
  history, picked and game-key leaves). Content names a condition by key, the
  way a dialog line's `when` or a scene's `trigger` already names a
  key: a key matching a condition id means that condition, any other
  key stays the game's own. The game evaluates the tree at runtime;
  DepthDriver only authors it, validates every reference it makes,
  and carries it in the data export. One silence is not kept
  (issue #2121): a content key one letter from a condition id is
  that condition mistyped, so `dd check` names it — as a note, in
  `depthdriver.data.condition_key_notes`; the key stays legal and
  every further key stays unexamined.

The interaction kinds a history leaf can name are declared on the
relation itself (`interactions` in relations.yaml); the game's log of
what has actually happened is likewise the game's, never stored here.

A picked leaf names a decision and one of its options, authored on a
subject — on its dialog, or on a story scene's script, the leaf does
not distinguish (docs/design/dialogue-choices.md): it holds when the
game's records say the player picked that option at that decision.
What was picked is recorded by the game, never here — the leaf only
gives the pick an authored, checkable identity.
"""
from __future__ import annotations

import copy

from depthdriver.config.load import Game, read_or_refuse
from depthdriver.config.schema import validate as validate_schema

PROGRESSION_SCHEMA = "dd.progression/1"
PROGRESSION_FILE = "progression.yaml"

_NODE_KEYS = ("all", "any", "not", "flag", "history", "picked", "key")
_HISTORY_KEYS = ("rel", "interaction", "from", "to", "times")
_PICKED_KEYS = ("subject", "decision", "option")


def load_progression(game: Game) -> dict:
    """The game's flags and conditions (`dd.progression/1`), or empty lists
    when the game has no file.

    Refuses in plain words when the file is malformed, repeats a flag,
    condition or stage, or is not the progression schema.
    """
    path = game.content / PROGRESSION_FILE
    if not path.is_file():
        return {"schema": PROGRESSION_SCHEMA, "flags": [], "conditions": []}
    doc = read_or_refuse(path, PROGRESSION_FILE) or {}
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
    for side, verb in (("from", "start from"), ("to", "point at")):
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


def _check_picked(game: Game, leaf: object, where: str,
                  subjects: set[tuple[str, str]] | None,
                  dialogs: dict[tuple[str, str], dict[str, list[str]]] | None) -> None:
    if not isinstance(leaf, dict):
        raise ValueError(f"{where}: a picked check is an object naming subject, decision and option")
    missing = [k for k in _PICKED_KEYS if k not in leaf]
    if missing:
        raise ValueError(f"{where}: the picked check does not say {', '.join(missing)}")
    unknown = [k for k in leaf if k not in _PICKED_KEYS]
    if unknown:
        raise ValueError(f"{where}: a picked check has no {', '.join(unknown)} "
                         f"(it names subject, decision and option)")
    ref = leaf["subject"]
    if not isinstance(ref, str) or "/" not in ref:
        raise ValueError(f"{where}: the picked check's subject must name a subject "
                         f"as type/id, got {ref!r}")
    type_id, _, subject_id = ref.partition("/")
    if type_id not in game.types:
        raise ValueError(f"{where}: unknown type {type_id!r} in picked subject {ref!r}")
    if subjects is not None and (type_id, subject_id) not in subjects:
        raise ValueError(f"{where}: no subject {ref!r} for the picked check to name")
    for label in ("decision", "option"):
        if not isinstance(leaf[label], str) or not leaf[label].strip():
            raise ValueError(f"{where}: the picked check's {label} must be an id, "
                             f"got {leaf[label]!r}")
    if dialogs is not None:
        declared = dialogs.get((type_id, subject_id))
        if declared is None:
            raise ValueError(f"{where}: subject {ref!r} declares no decisions for the "
                             f"picked check to name (author them on its dialog)")
        options = declared.get(leaf["decision"])
        if options is None:
            raise ValueError(f"{where}: subject {ref!r} declares no decision "
                             f"{leaf['decision']!r} (its decisions are: "
                             f"{', '.join(declared)})")
        if leaf["option"] not in options:
            raise ValueError(f"{where}: decision {leaf['decision']!r} on subject {ref!r} "
                             f"offers no option {leaf['option']!r} (its options are: "
                             f"{', '.join(options)})")


def _check_node(game: Game, node: object, where: str, progression: dict,
                relations: dict, subjects: set[tuple[str, str]] | None,
                dialogs: dict[tuple[str, str], dict[str, list[str]]] | None = None) -> None:
    if not isinstance(node, dict) or not node:
        raise ValueError(f"{where}: a condition check is one of all, any, not, flag, "
                         f"history, picked or key, got {node!r}")
    shapes = [k for k in _NODE_KEYS if k in node]
    if len(shapes) != 1:
        raise ValueError(f"{where}: a condition check is exactly one of all, any, not, "
                         f"flag, history, picked or key (this one names "
                         f"{', '.join(shapes) or 'none'})")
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
                        progression, relations, subjects, dialogs)
    elif shape == "not":
        _check_node(game, node["not"], f"{where}, not", progression, relations,
                    subjects, dialogs)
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
    elif shape == "picked":
        _check_picked(game, node["picked"], where, subjects, dialogs)
    elif shape == "key":
        key = node["key"]
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"{where}: a key check names a key the game resolves, got {key!r}")
        if condition_for(progression, key) is not None:
            raise ValueError(f"{where}: {key!r} is a condition defined in progression.yaml — "
                             f"conditions cannot build on other conditions; write its "
                             f"checks here, or name a key only the game knows")


def check_condition(game: Game, definition: dict, progression: dict, relations: dict,
                    subjects: set[tuple[str, str]] | None = None,
                    dialogs: dict[tuple[str, str], dict[str, list[str]]] | None = None) -> None:
    """Validate one condition definition (its `id` plus its check tree).

    Every reference must resolve: flags and their stages, relations and
    the interactions they record, the types at a history check's ends —
    and, when `subjects` (a set of (type, id) pairs) is given, the
    subjects themselves. When `dialogs` (each subject's authored
    decisions and their options, as `dialog_decisions` indexes them) is
    given, a picked check's decision and option resolve against the
    named subject's authored decisions as well. Raises ValueError in
    plain words at the first problem; nothing is written by checking.
    """
    if not isinstance(definition, dict) or not definition.get("id"):
        raise ValueError("a condition is an object with an id and one check tree")
    where = f"condition {definition['id']!r}"
    node = {k: v for k, v in definition.items() if k != "id"}
    if not node:
        raise ValueError(f"{where}: it has no checks — say what must hold for it to be true")
    _check_node(game, node, where, progression, relations, subjects, dialogs)


def progression_problems(store) -> list[str]:
    """Plain-words problems with the game's progression file, for `dd check`.

    The file's own shape is reported by the loader (run_check loads it
    directly, like relations); this checks what only the store can: that
    every condition's references resolve, subjects included. A game whose
    catalogs do not load has those problems already and gets none here.
    """
    from depthdriver.data import dialog_decisions, load_relations

    game = store.game
    try:
        progression = load_progression(game)
        relations = load_relations(game)
    except ValueError:
        return []
    subjects = {(entry["type"], entry["id"]) for entry in store.list_subjects()}
    dialogs = dialog_decisions(store)
    out: list[str] = []
    for definition in progression["conditions"]:
        try:
            check_condition(game, definition, progression, relations, subjects, dialogs)
        except ValueError as exc:
            out.append(str(exc))
    return out


def export_progression(store, validate_conditions: bool = True) -> dict:
    """The flags, conditions and relations the data export carries.

    The definitions as authored, deep-copied. Condition trees are
    validated as they are gathered (catalog references and types; the
    subjects a history or picked check names, and the decisions and
    options a picked check points at, are `dd check`'s to refuse, since
    the export must still be writable for a game mid-edit) so a
    malformed condition never reaches the game's reader silently.
    `validate_conditions=False` carries the definitions unvalidated —
    the staleness comparison in `export_problems` reads the export as
    authored when a broken condition refuses the export itself
    (issue #1897).
    """
    from depthdriver.data import load_relations

    game = store.game
    progression = load_progression(game)
    relations = load_relations(game)
    if validate_conditions:
        for definition in progression["conditions"]:
            check_condition(game, definition, progression, relations)
    return {"flags": copy.deepcopy(progression["flags"]),
            "conditions": copy.deepcopy(progression["conditions"]),
            "relations": copy.deepcopy(relations.get("relations") or [])}
