"""The signal chain: stages, steps and cables (Part 7 of the design).

A subject is a chain from input to output. The chain is an ordered list of five fixed stages
(Idea, Shape, Extras, Make, Finish); a stage holds an ordered list of step instances. A step
instance is one thing that happens: ``{id, kind, params, on}``. In this first cut a step is one
of the type's steps as it stands today (fields plus the actions it offers), placed in a stage by
the shipped default mapping, or by a per-step ``stage:`` override in the type file.

Cables: each kind declares what it takes and what it gives (``picture``, ``mesh``, ``clip``,
``sound``; ``sheet_set`` and ``table`` are later kinds). Neighbouring steps are checked, so a
step that cannot take what the previous steps make is refused (S4): it cannot run. The check
runs in ``dd check`` and again when a job starts in the studio.

Extras is a side chain (S7): its steps branch off the signal where Extras starts and mix back
in where it ends, so they are checked against the signal at the entry, and what they make is
added to the signal after Extras.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from depthdriver.core import catalog

if TYPE_CHECKING:
    from depthdriver.config.load import Game

STAGES: tuple[tuple[str, str, str], ...] = (
    ("idea", "Idea", "The text and pictures going in: summary, lore tags, reference pictures, rough sketch"),
    ("shape", "Shape", "First pictures, edits, the 3D model: the character of the result"),
    ("extras", "Extras", "Side processing that is mixed back in: variants, pieces on layers, an outline pass on one part"),
    ("make", "Make", "The full-size final result: final pictures, clips, sheets at working size"),
    ("finish", "Finish", "Downscale, pixelate, palette, trim, pack, the game's export size"),
)
STAGE_IDS = tuple(s[0] for s in STAGES)
STAGE_LABELS = {s[0]: s[1] for s in STAGES}
STAGE_ABOUT = {s[0]: s[2] for s in STAGES}

# The signal words kinds use. sheet_set and table are later kinds; nothing in the catalog
# uses them yet, but they are valid words so a new kind cannot sneak in unlabelled.
CABLES = ("picture", "mesh", "clip", "sound", "sheet_set", "table")
CABLE_WORDS = {"picture": "a picture", "mesh": "a 3D model", "clip": "a clip", "sound": "a sound",
               "sheet_set": "a sheet set", "table": "a table"}
MAKES_TO_CABLE = {"still": "picture", "mesh": "mesh", "clip": "clip", "sound": "sound",
                  "check": None, "data": None}

# Actions that are finish work (downscale, pixelate, palette, trim, pack) rather than makers
# of new pictures. A step that only does these is a finish step.
FINISH_ACTIONS = frozenset({"pixel", "palette-snap", "sheet", "frame"})

# The old `pixel` action id is a legacy alias for the pixelate step kind (7.3): it means
# "the pixelate step at the end of the Finish stage". Kind marks use the kind id.
KIND_ALIAS = {"pixel": "pixelate"}


def _takes_list(spec: dict) -> list[str]:
    raw = spec.get("takes", "none")
    return [] if raw == "none" else [raw] if isinstance(raw, str) else list(raw)


def takes_of(action: str) -> list[str]:
    """What the action needs before it can run ([] when it creates from the step's fields)."""
    return _takes_list(catalog.actions()[action])


def gives_of(action: str) -> str | None:
    """What the action makes as signal (None when it only checks or reports facts)."""
    return MAKES_TO_CABLE[catalog.actions()[action]["makes"]]


def kinds() -> dict[str, dict]:
    """The step kinds: every action, under its kind id, with what it takes and gives."""
    out: dict[str, dict] = {}
    for action, spec in catalog.actions().items():
        kind = KIND_ALIAS.get(action, action)
        out.setdefault(kind, {"label": spec["label"], "actions": [], "takes": _takes_list(spec),
                              "gives": gives_of(action)})
        out[kind]["actions"].append(action)
    return out


def kind_of(action: str) -> str:
    return KIND_ALIAS.get(action, action)


def _label(game: Game, type_id: str, step_id: str) -> str:
    if step_id == "start":
        return "Start"
    if step_id == "export":
        return "Send to the game"
    spec = game.step_spec(type_id, step_id)
    return spec.get("label") or step_id.replace("-", " ").replace("_", " ").capitalize()


def _is_generating(action: str) -> bool:
    """Creates signal from the step's fields: takes nothing, makes a picture, a model or a clip."""
    spec = catalog.actions()[action]
    return not _takes_list(spec) and spec["makes"] in ("still", "mesh", "clip")


def _is_making(action: str) -> bool:
    """Makes new signal from signal it takes (an edit, a variant, a clip from a model)."""
    spec = catalog.actions()[action]
    return bool(_takes_list(spec)) and spec["makes"] in ("still", "mesh", "clip") and action not in FINISH_ACTIONS


def _step_class(game: Game, type_id: str, step_id: str) -> str:
    """maker (it makes signal), finish (only finish work), or neutral (fields, checks, sound)."""
    actions = (game.step_spec(type_id, step_id).get("actions") or [])
    if any(_is_generating(a) or _is_making(a) for a in actions):
        return "maker"
    if any(a in FINISH_ACTIONS for a in actions):
        return "finish"
    return "neutral"


def stage_for(game: Game, type_id: str, step_id: str) -> str:
    """The stage of one step: the type file's ``stage:`` override when it names one, else the
    shipped default. The default: steps before the first maker are Idea; the first maker is
    Shape; makers after it are Make; a finish-only step after the last maker is Finish; a
    step that makes nothing rides along with the step before it."""
    if step_id == "start":
        return "idea"
    if step_id == "export":
        return "finish"
    spec = game.step_spec(type_id, step_id)
    if spec.get("stage") in STAGE_IDS:
        return spec["stage"]
    steps = game.steps(type_id)
    classes = [_step_class(game, type_id, s) for s in steps]
    makers = [i for i, c in enumerate(classes) if c == "maker"]
    if not makers:
        return "idea"
    i = steps.index(step_id)
    first, last = makers[0], makers[-1]
    if i < first:
        return "idea"
    if i == first:
        return "shape"
    if classes[i] == "maker":
        return "make"
    if classes[i] == "finish":
        return "finish" if i > last else "make"
    return stage_for(game, type_id, steps[i - 1]) if i > 0 else "idea"


def step_signature(game: Game, type_id: str, step_id: str) -> dict:
    """What one step takes and gives, as sets of cable words."""
    actions = (game.step_spec(type_id, step_id).get("actions") or [])
    takes = {t for a in actions for t in takes_of(a)}
    gives = {g for a in actions for g in [gives_of(a)] if g}
    return {"takes": sorted(takes), "gives": sorted(gives)}


def pack_instances(game: Game, type_id: str) -> list[dict]:
    """The pack's default chain steps for a type, as step instances (empty when there is no pack).

    A pack step's instance id is `pack:<stage>:<kind>`; its params are resolved against the
    game (export sizes, the style lock's palette). A step kind the chain does not know is
    skipped here — the pack's own validation already refuses it at load."""
    from depthdriver.style import packs as packs_mod  # lazy: packs imports this module

    pack = game.pack
    if not pack:
        return []
    out: list[dict] = []
    for step in packs_mod.chain_steps(pack, game):
        info = kinds().get(step["step"])
        if info is None:
            continue
        out.append({"id": f"pack:{step['stage']}:{step['step']}", "label": info["label"], "stage": step["stage"],
                    "on": True, "params": step["params"], "actions": list(info["actions"]),
                    "takes": list(info["takes"]), "gives": [info["gives"]] if info["gives"] else []})
    return out


def chain_for(game: Game, type_id: str) -> dict:
    """The type's chain: the five stages, each with its step instances in order. Start and
    export are instances too (the input picture, and sending the finished work).

    The pack's default steps come after the type's own steps in their stage, except when the
    chain already has a step of the same kind — the type's step IS that instance (a type's
    `pixel` step satisfies the pack's pixelate, wherever it sits)."""
    stages = [{"id": sid, "label": STAGE_LABELS[sid], "about": STAGE_ABOUT[sid], "steps": []}
              for sid in STAGE_IDS]
    by_id = {s["id"]: s for s in stages}
    for step_id in ["start", *game.steps(type_id), "export"]:
        stage = stage_for(game, type_id, step_id)
        sig = step_signature(game, type_id, step_id)
        by_id[stage]["steps"].append({
            "id": step_id, "label": _label(game, type_id, step_id), "stage": stage,
            "on": True, "params": {}, "actions": list(game.step_spec(type_id, step_id)["actions"]),
            "takes": sig["takes"], "gives": sig["gives"]})
    have = {kind_of(a) for s in stages for inst in s["steps"] for a in inst["actions"]}
    for inst in pack_instances(game, type_id):
        if kind_of(inst["actions"][0]) in have:
            continue
        steps = by_id[inst["stage"]]["steps"]
        # The finish pass runs before the export step sends the work out.
        at = next((i for i, s in enumerate(steps) if s["id"] == "export"), len(steps))
        steps.insert(at, inst)
    return {"type": type_id, "stages": stages}


def _flat_instances(game: Game, type_id: str) -> list[dict]:
    return [inst for stage in chain_for(game, type_id)["stages"] for inst in stage["steps"]]


def _runnable(action: str, available: set[str], own_other: set[str]) -> bool:
    """An action can run when it takes nothing, or when what it takes is in the signal before
    the step or made by another action on the same step. It cannot feed itself: pixelate
    takes a picture and makes one, so it still needs a picture from somewhere else."""
    takes = takes_of(action)
    if not takes:
        return True
    return any(t in available or t in own_other for t in takes)


def _walk(game: Game, type_id: str) -> list[str]:
    """Cable problems in the type's chain, in plain words (empty list = the chain can run)."""
    problems: list[str] = []
    label = game.types[type_id]["label"]
    instances = _flat_instances(game, type_id)
    available: set[str] = {"picture"}  # Start's input: the reference picture and the text going in
    last: tuple[str, str, set[str]] | None = None  # (step id, label, gives) of the last step that made anything

    def check_step(inst: dict, pool: set[str]) -> set[str]:
        mine = {g for g in inst["gives"]}
        for action in inst["actions"]:
            own_other = {gives_of(a) for a in inst["actions"] if a != action and gives_of(a)}
            if not _runnable(action, pool, own_other):
                need = " or ".join(CABLE_WORDS[t] for t in takes_of(action))
                text = (f"{label} > {inst['label']}: {catalog.actions()[action]['label']} needs {need}, "
                        f"but nothing before it makes one")
                if last:
                    made = " and ".join(CABLE_WORDS[g] for g in sorted(last[2]))
                    text += f" (the last step that makes anything, {last[1]}, makes {made})"
                problems.append(text)
                break
        return pool | mine

    i = 0
    while i < len(instances):
        inst = instances[i]
        if inst["id"] in ("start", "export"):
            i += 1
            continue
        if inst["stage"] == "extras":
            side = set(available)
            while i < len(instances) and instances[i]["stage"] == "extras" and instances[i]["id"] not in ("start", "export"):
                side = check_step(instances[i], side)
                if instances[i]["gives"]:
                    last = (instances[i]["id"], instances[i]["label"], set(instances[i]["gives"]))
                i += 1
            available |= side  # the side chain's result is mixed back in
            continue
        available = check_step(inst, available)
        if inst["gives"]:
            last = (inst["id"], inst["label"], set(inst["gives"]))
        i += 1
    return problems


def validate_chain(game: Game, type_id: str) -> list[str]:
    """Cable problems in one type's chain (empty list = it can run)."""
    return _walk(game, type_id)


def check_chains(game: Game) -> list[str]:
    """Cable problems in every type's chain, in type order."""
    out: list[str] = []
    for type_id in game.type_ids():
        out += validate_chain(game, type_id)
    return out


def apply_edits(game: Game, type_id: str, edits: object) -> tuple[list[dict], list[str]]:
    """A subject's own chain edits (S5): its steps, in order, after its edits.

    Edits live on the subject record (`chain.edits`) and are committed with it. Each edit is
    an object with `op` and `step`: `bypass` switches a step off (later steps stay open past
    it), `remove` takes it out, `move` puts it at another position (`to`: the step id to sit
    before, or null for the end of the working chain, just before Send to the game). Returns ([{"id": ..., "bypassed": bool}], problems) in plain
    words; a step the edits do not name keeps its place. Inserting a step is a later step: it
    needs a new instance id, which edits cannot name yet."""
    base = ["start", *game.steps(type_id), "export"]
    if edits is None:
        return [{"id": s, "bypassed": False} for s in base], []
    if not isinstance(edits, list):
        return [{"id": s, "bypassed": False} for s in base], ["chain edits must be a list of changes"]
    steps = list(base)
    bypassed: set[str] = set()
    problems: list[str] = []
    for i, edit in enumerate(edits):
        where = f"chain edit {i + 1}"
        if not isinstance(edit, dict):
            problems.append(f"{where} is not a change")
            continue
        op, sid = edit.get("op"), edit.get("step")
        if op not in ("bypass", "remove", "move"):
            problems.append(f"{where}: {op!r} is not a change I know (bypass, remove, move)")
            continue
        if sid in ("start", "export"):
            problems.append(f"{where}: {sid} is always there and cannot be changed")
            continue
        if sid not in base:
            problems.append(f"{where}: there is no step {sid!r} on a {type_id}")
            continue
        if op == "bypass":
            if sid in bypassed:
                problems.append(f"{where}: {sid} is already switched off")
            elif sid not in steps:
                problems.append(f"{where}: {sid} was already taken out")
            else:
                bypassed.add(sid)
        elif op == "remove":
            if sid not in steps:
                problems.append(f"{where}: {sid} was already taken out")
            else:
                steps.remove(sid)
                bypassed.discard(sid)
        else:  # move
            to = edit.get("to")
            if sid not in steps:
                problems.append(f"{where}: {sid} was already taken out")
            elif to == "start":
                problems.append(f"{where}: steps sit after Start")
            elif to is not None and to not in steps:
                problems.append(f"{where}: there is no step {to!r} to move {sid} before")
            elif to == sid:
                problems.append(f"{where}: {sid} cannot move before itself")
            else:
                steps.remove(sid)
                if to is None:
                    steps.insert(steps.index("export"), sid)
                else:
                    steps.insert(steps.index(to), sid)
    return [{"id": s, "bypassed": s in bypassed} for s in steps], problems


def signal_before(game: Game, type_id: str, step_id: str) -> set[str]:
    """The signal available before one step: what Start and the earlier steps made, with an
    Extras side chain mixed back in where it ends."""
    available: set[str] = {"picture"}
    for inst in _flat_instances(game, type_id):
        if inst["id"] == step_id:
            return available
        if inst["id"] in ("start", "export"):
            continue
        if inst["stage"] == "extras":
            side = set(available)
            side |= {g for g in inst["gives"]}
            available |= side
            continue
        available |= {g for g in inst["gives"]}
    return available


def action_block(game: Game, type_id: str, step_id: str, action: str) -> str | None:
    """Why one action cannot run on one step, in plain words (None when it can). The static
    form: the signal before the step, plus what the step's other actions make."""
    inst = next((s for s in _flat_instances(game, type_id) if s["id"] == step_id), None)
    if inst is None:
        return f"no step {step_id} on {type_id}"
    available = signal_before(game, type_id, step_id)
    own_other = {gives_of(a) for a in inst["actions"] if a != action and gives_of(a)}
    if _runnable(action, available, own_other):
        return None
    need = " or ".join(CABLE_WORDS[t] for t in takes_of(action))
    return (f"{catalog.actions()[action]['label']} needs {need}, but nothing before "
            f"{inst['label']} makes one")
