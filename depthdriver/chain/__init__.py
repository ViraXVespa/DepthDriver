"""The signal chain: stages, steps and cables (Part 7 of the design).

A subject is a chain from input to output. The chain is an ordered list of five fixed stages
(Idea, Shape, Extras, Make, Finish); a stage holds an ordered list of step instances. A step
instance is one thing that happens: ``{id, kind, params, on}``. A type's steps as they stand
today (fields plus the actions they offer) are instances, placed in a stage by the shipped
default mapping, or by a per-step ``stage:`` override in the type file; a style pack's default
chain adds its own instances at the end of their stage. A subject's own edits (S5) then bypass,
remove, move, insert, set the settings of, and link steps: an inserted step is a new instance
of one kind, named by the edit that adds it.

Cables: each kind declares what it takes and what it gives (``picture``, ``mesh``, ``clip``,
``sound``; ``sheet_set`` and ``table`` are later kinds). Neighbouring steps are checked, so a
step that cannot take what the previous steps make is refused (S4): it cannot run. The check
runs in ``dd check`` and again when a job starts in the studio.

Extras is a side chain (S7): its steps branch off the signal where Extras starts and mix back
in where it ends, so they are checked against the signal at the entry, and what they make is
added to the signal after Extras.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import TYPE_CHECKING

from depthdriver import shipcatalog as catalog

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
FINISH_ACTIONS = frozenset({"pixel", "palette-snap", "normal-map", "material-maps", "unfake", "sheet", "frame",
                            "majority-vote", "lone-cleanup", "outline", "shade-steps"})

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


@lru_cache(maxsize=None)
def kinds() -> dict[str, dict]:
    """The step kinds: every action, under its kind id, with what it takes and gives.

    Cached like the catalog loaders it is built from (callers loop it — the
    Build list asks once per mark); the result is shared, so callers read it
    and never mutate it, exactly as they already treat `catalog.actions()`."""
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
        return "Send to the project"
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


def stage_for(game: Game, type_id: str, step_id: str, _classes: list[str] | None = None) -> str:
    """The stage of one step: the type file's ``stage:`` override when it names one, else the
    shipped default. The default: steps before the first maker are Idea; the first maker is
    Shape; makers after it are Make; a finish-only step after the last maker is Finish; a
    step that makes nothing rides along with the step before it.

    `_classes` is the type's step classes precomputed by a caller that is
    about to ask for every step (`base_instances`): the classes are a pure
    function of the type's steps, so sharing one computation changes no
    answer — it only stops the per-step O(n) reclassification."""
    if step_id == "start":
        return "idea"
    if step_id == "export":
        return "finish"
    spec = game.step_spec(type_id, step_id)
    if spec.get("stage") in STAGE_IDS:
        return spec["stage"]
    steps = game.steps(type_id)
    classes = _classes if _classes is not None else [_step_class(game, type_id, s) for s in steps]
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
    return stage_for(game, type_id, steps[i - 1], classes) if i > 0 else "idea"


def step_signature(game: Game, type_id: str, step_id: str) -> dict:
    """What one step takes and gives, as sets of cable words."""
    actions = (game.step_spec(type_id, step_id).get("actions") or [])
    takes = {t for a in actions for t in takes_of(a)}
    gives = {g for a in actions for g in [gives_of(a)] if g}
    return {"takes": sorted(takes), "gives": sorted(gives)}


def pack_instances(game: Game, type_id: str) -> list[dict]:
    """The pack's default chain steps for a type, as step instances (empty when there is no pack).

    A pack step's instance id is `pack:<stage>:<kind>`; a pack that names the same kind
    again in the same stage numbers the later ones (`pack:<stage>:<kind>-2`, `-3`, …),
    so every step the pack names is an instance of its own — the same kind can appear
    many times and at many positions (signal-chain.md §7.2, issue #1905). Its params are
    resolved against the game (export sizes, the style lock's palette). A step kind the
    chain does not know is skipped here — the pack's own validation already refuses it
    at load."""
    from depthdriver.style import packs as packs_mod  # lazy: packs imports this module

    pack = game.pack
    if not pack:
        return []
    out: list[dict] = []
    seen: dict[tuple[str, str], int] = {}
    for step in packs_mod.chain_steps(pack, game, type_id):
        info = kinds().get(step["step"])
        if info is None:
            continue
        key = (step["stage"], step["step"])
        seen[key] = seen.get(key, 0) + 1
        iid = f"pack:{step['stage']}:{step['step']}"
        if seen[key] > 1:
            iid = f"{iid}-{seen[key]}"
        out.append({"id": iid, "label": info["label"], "stage": step["stage"],
                    "on": True, "params": step["params"], "actions": list(info["actions"]),
                    "takes": list(info["takes"]), "gives": [info["gives"]] if info["gives"] else []})
    return out


def base_instances(game: Game, type_id: str) -> list[dict]:
    """The type's chain before a subject's own edits, as one ordered list of instances:
    Start, the type's steps, the pack's default steps, Send to the project.

    A pack step sits at the end of its stage: after the last step of that stage (the
    export step does not count, so Finish steps land just before it), or, when the
    type has no step in that stage, before the first step of a later stage. Every
    pack step stands, even when the type already has a step of the same kind or the
    pack names the kind twice: neither step is dropped (the Author's ruling on issue
    #1905). The overlap is flagged where the pack is chosen and in `dd check`
    (`packs.overlap_warnings`), and each step can be switched off on its own, by
    its instance id. Each instance: {id, label, stage, source ("type" or "pack"),
    kind (a kind id, for pack steps), actions, takes, gives, params, brick, as}."""
    out: list[dict] = []
    steps = game.steps(type_id)
    classes = [_step_class(game, type_id, s) for s in steps]
    for step_id in ["start", *steps, "export"]:
        stage = stage_for(game, type_id, step_id, classes)
        sig = step_signature(game, type_id, step_id)
        spec = game.step_spec(type_id, step_id)
        out.append({"id": step_id, "label": _label(game, type_id, step_id), "stage": stage,
                    "source": "type", "kind": None,
                    "actions": list(spec["actions"]), "takes": sig["takes"], "gives": sig["gives"],
                    "params": {}, "brick": spec.get("brick"), "as": spec.get("as")})
    for inst in pack_instances(game, type_id):
        kind = kind_of(inst["actions"][0])
        entry = {"id": inst["id"], "label": inst["label"], "stage": inst["stage"],
                 "source": "pack", "kind": kind, "actions": list(inst["actions"]),
                 "takes": list(inst["takes"]), "gives": list(inst["gives"]),
                 "params": dict(inst["params"]), "brick": None, "as": None}
        stage_at = STAGE_IDS.index(inst["stage"])
        at = next((i + 1 for i in range(len(out) - 1, -1, -1)
                   if out[i]["stage"] == inst["stage"] and out[i]["id"] != "export"), None)
        if at is None:
            at = next((i for i, o in enumerate(out) if STAGE_IDS.index(o["stage"]) > stage_at), len(out) - 1)
        out.insert(at, entry)
    return out


def chain_for(game: Game, type_id: str) -> dict:
    """The type's chain: the five stages, each with its step instances in order. Start and
    export are instances too (the input picture, and sending the finished work)."""
    stages = [{"id": sid, "label": STAGE_LABELS[sid], "about": STAGE_ABOUT[sid], "steps": []}
              for sid in STAGE_IDS]
    by_id = {s["id"]: s for s in stages}
    for inst in base_instances(game, type_id):
        by_id[inst["stage"]]["steps"].append({**inst, "on": True})
    return {"type": type_id, "stages": stages}


def _runnable(action: str, available: set[str], own_other: set[str]) -> bool:
    """An action can run when it takes nothing, or when what it takes is in the signal before
    the step or made by another action on the same step. It cannot feed itself: pixelate
    takes a picture and makes one, so it still needs a picture from somewhere else."""
    takes = takes_of(action)
    if not takes:
        return True
    return any(t in available or t in own_other for t in takes)


def _walk(game: Game, type_id: str, instances: list[dict] | None = None) -> list[str]:
    """Cable problems in a chain, in plain words (empty list = the chain can run).
    Walks the type's chain, or the instance list given (a subject's own chain)."""
    problems: list[str] = []
    label = game.types[type_id]["label"]
    instances = base_instances(game, type_id) if instances is None else instances
    available: set[str] = {"picture"}  # Start's input: the reference picture and the text going in
    last: tuple[str, str, set[str]] | None = None  # (step id, label, gives) of the last step that made anything

    def check_step(inst: dict, pool: set[str]) -> set[str]:
        # A switched-off step does not run, so it makes nothing and its own
        # actions are not problems (issue #1263). The studio already refuses
        # to run one.
        if inst.get("bypassed"):
            return pool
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
                if instances[i]["gives"] and not instances[i].get("bypassed"):
                    last = (instances[i]["id"], instances[i]["label"], set(instances[i]["gives"]))
                i += 1
            available |= side  # the side chain's result is mixed back in
            continue
        available = check_step(inst, available)
        if inst["gives"] and not inst.get("bypassed"):
            last = (inst["id"], inst["label"], set(inst["gives"]))
        i += 1
    return problems


def validate_chain(game: Game, type_id: str) -> list[str]:
    """Cable problems in one type's chain (empty list = it can run)."""
    return _walk(game, type_id)


def validate_subject_chain(game: Game, type_id: str, edits: object) -> list[str]:
    """Cable problems in one subject's own chain: its type's chain after its edits,
    inserted steps included. Edit problems come back first (the chain cannot be
    walked until its edits make sense)."""
    instances, problems = instances_for(game, type_id, edits)
    if problems:
        return problems
    return _walk(game, type_id, instances)


def check_chains(game: Game) -> list[str]:
    """Cable problems in every type's chain, in type order."""
    out: list[str] = []
    for type_id in game.type_ids():
        out += validate_chain(game, type_id)
    return out


_STEP_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _plain_value(value: object) -> bool:
    """Step settings hold plain values: words, numbers, yes/no, or lists of words."""
    if isinstance(value, (str, int, float, bool)):
        return True
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _check_params(where: str, params: object, problems: list[str]) -> dict | None:
    """An edit's settings as a dict, or None (with the problem recorded) when they do not fit."""
    if not isinstance(params, dict) or any(not _plain_value(v) for v in params.values()):
        problems.append(f"{where}: settings must be an object of plain values (words, numbers, yes or no)")
        return None
    return dict(params)


def _entry(inst: dict, bypassed: bool, params: dict, link: str | None, own: dict | None = None) -> dict:
    return {"id": inst["id"], "label": inst["label"], "stage": inst["stage"], "source": inst["source"],
            "kind": inst["kind"], "actions": list(inst["actions"]), "takes": list(inst["takes"]),
            "gives": list(inst["gives"]), "bypassed": bypassed, "params": params,
            "own_params": dict(inst["params"]) if own is None else own, "link": link,
            "brick": inst.get("brick"), "as": inst.get("as")}


def instances_for(game: Game, type_id: str, edits: object = None) -> tuple[list[dict], list[str]]:
    """A subject's chain instances after its own edits — the same walk as
    `apply_edits`, named for the callers that want the instances themselves."""
    return apply_edits(game, type_id, edits)


def apply_edits(game: Game, type_id: str, edits: object) -> tuple[list[dict], list[str]]:
    """A subject's own chain edits (S5): its steps, in order, after its edits.

    Edits live on the subject record (`chain.edits`) and are committed with it. Each edit
    is an object with `op` and `step`:

    - `bypass` switches a step off (later steps stay open past it);
    - `remove` takes it out;
    - `move` puts it at another position (`to`: the step id to sit before, or null for
      the end of the working chain, just before Send to the project);
    - `insert` adds a new step of one `kind`, named by `step` (the instance id later
      edits can name), sitting before `to` (or at the end), with optional `params`,
      `stage` and `label`;
    - `params` replaces a step's own settings (plain values);
    - `link` makes a step take its settings from the step named by `with`, so a change
      to that step's settings applies to both (S8). Links stay flat: a step that
      already takes its settings from another is not a link target, and a step
      that is already a source is not linked on or removed until those steps
      unlink. `unlink` gives a step its own settings back (it keeps the settings
      it had through the link).

    An edit may name a type step, a pack step, or a step an earlier edit in the same
    list inserted. Returns (entries, problems), problems in plain words; each entry is
    the full instance (id, label, stage, kind, settings, link) plus `bypassed`. A step
    the edits do not name keeps its place and its settings."""
    base = base_instances(game, type_id)
    plain = [_entry(i, False, dict(i["params"]), None) for i in base]
    if edits is None:
        return plain, []
    if not isinstance(edits, list):
        return plain, ["chain edits must be a list of changes"]
    work = [{"inst": i, "bypassed": False, "own": dict(i["params"]), "link": None} for i in base]
    gone: set[str] = set()
    problems: list[str] = []

    def find(sid: object) -> dict | None:
        return next((w for w in work if w["inst"]["id"] == sid), None)

    for i, edit in enumerate(edits):
        where = f"chain edit {i + 1}"
        if not isinstance(edit, dict):
            problems.append(f"{where} is not a change")
            continue
        op, sid = edit.get("op"), edit.get("step")
        if op not in ("bypass", "remove", "move", "insert", "params", "link", "unlink"):
            problems.append(f"{where}: {op!r} is not a change I know (bypass, remove, move, insert, params, link, unlink)")
            continue
        if not isinstance(sid, str):
            problems.append(f"{where}: {sid!r} is not a step name I can use (lowercase letters, numbers, - and _)")
            continue
        if op == "insert":
            kind = edit.get("kind")
            if sid in ("start", "export"):
                problems.append(f"{where}: {sid} is always there and cannot be changed")
                continue
            if not isinstance(sid, str) or not _STEP_ID.fullmatch(sid):
                problems.append(f"{where}: {sid!r} is not a step name I can use (lowercase letters, numbers, - and _)")
                continue
            if find(sid) is not None:
                problems.append(f"{where}: there is already a step {sid!r} on this subject")
                continue
            info = kinds().get(kind) if isinstance(kind, str) else None
            if info is None:
                problems.append(f"{where}: {kind!r} is not a step kind I know")
                continue
            to = edit.get("to")
            if to == "start":
                problems.append(f"{where}: steps sit after Start")
                continue
            target = find(to) if to is not None else None
            if to is not None and target is None:
                problems.append(f"{where}: there is no step {to!r} to put {sid} before")
                continue
            stage = edit.get("stage")
            if stage is not None and stage not in STAGE_IDS:
                problems.append(f"{where}: {stage!r} is not a stage (idea, shape, extras, make, finish)")
                continue
            params = _check_params(where, edit.get("params") or {}, problems)
            if params is None:
                continue
            anchor = target if target is not None else find("export")
            inst = {"id": sid, "label": str(edit.get("label") or info["label"]),
                    "stage": stage or anchor["inst"]["stage"], "source": "added", "kind": kind,
                    "actions": list(info["actions"]), "takes": list(info["takes"]),
                    "gives": [info["gives"]] if info["gives"] else [], "params": {},
                    "brick": None, "as": None}
            work.insert(work.index(anchor), {"inst": inst, "bypassed": False, "own": params, "link": None})
            gone.discard(sid)
            continue
        if sid in ("start", "export"):
            problems.append(f"{where}: {sid} is always there and cannot be changed")
            continue
        w = find(sid)
        if w is None:
            if sid in gone:
                problems.append(f"{where}: {sid} was already taken out")
            else:
                problems.append(f"{where}: there is no step {sid!r} on a {type_id}")
            continue
        if op == "bypass":
            if w["bypassed"]:
                problems.append(f"{where}: {sid} is already switched off")
            else:
                w["bypassed"] = True
        elif op == "remove":
            holders = [other["inst"]["id"] for other in work if other["link"] == sid]
            if holders:
                for holder in holders:
                    problems.append(f"{where}: {holder} takes its settings from {sid} — unlink it first")
            else:
                work.remove(w)
                gone.add(sid)
        elif op == "move":
            to = edit.get("to")
            if to == "start":
                problems.append(f"{where}: steps sit after Start")
            elif to is not None and find(to) is None:
                problems.append(f"{where}: there is no step {to!r} to move {sid} before")
            elif to == sid:
                problems.append(f"{where}: {sid} cannot move before itself")
            else:
                work.remove(w)
                if to is None:
                    work.insert(work.index(find("export")), w)
                else:
                    work.insert(work.index(find(to)), w)
        elif op == "params":
            if w["link"]:
                problems.append(f"{where}: {sid} takes its settings from {w['link']} — change them there, or unlink {sid} first")
            else:
                params = _check_params(where, edit.get("params"), problems)
                if params is not None:
                    w["own"] = params
        elif op == "link":
            other = edit.get("with")
            if other == sid:
                problems.append(f"{where}: {sid} cannot take its settings from itself")
            elif w["link"]:
                problems.append(f"{where}: {sid} already takes its settings from {w['link']} — unlink it first")
            else:
                o = find(other)
                if o is None:
                    problems.append(f"{where}: there is no step {other!r} for {sid} to take its settings from")
                elif o["link"]:
                    problems.append(f"{where}: {other} takes its own settings from {o['link']} — link {sid} to {o['link']} instead")
                else:
                    holders = [other_w["inst"]["id"] for other_w in work if other_w["link"] == sid]
                    if holders:
                        for holder in holders:
                            problems.append(f"{where}: {sid} is the source for {holder} — "
                                            f"link {holder} to {other} instead, or unlink it first")
                    else:
                        w["link"] = other
        elif op == "unlink":
            if not w["link"]:
                problems.append(f"{where}: {sid} does not take its settings from another step")
            else:
                source = find(w["link"])
                if source is None:
                    problems.append(f"{where}: {sid} takes its settings from {w['link']}, which is not on this chain")
                    w["link"] = None
                else:
                    w["own"] = dict(source["own"])
                    w["link"] = None
    out = []
    for w in work:
        link = w["link"]
        if link:
            source = find(link)
            if source is None:
                problems.append(f"{w['inst']['id']} takes its settings from {link}, "
                                f"which is not on this chain — using its own settings")
                eff, link = dict(w["own"]), None
            else:
                eff = dict(source["own"])
        else:
            eff = dict(w["own"])
        out.append(_entry(w["inst"], w["bypassed"], eff, link, own=dict(w["own"])))
    return out, problems


def signal_before(game: Game, type_id: str, step_id: str) -> set[str]:
    """The signal available before one step: what Start and the earlier steps made, with an
    Extras side chain mixed back in where it ends."""
    available: set[str] = {"picture"}
    for inst in base_instances(game, type_id):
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
    inst = next((s for s in base_instances(game, type_id) if s["id"] == step_id), None)
    if inst is None:
        return f"no step {step_id} on {type_id}"
    available = signal_before(game, type_id, step_id)
    own_other = {gives_of(a) for a in inst["actions"] if a != action and gives_of(a)}
    if _runnable(action, available, own_other):
        return None
    need = " or ".join(CABLE_WORDS[t] for t in takes_of(action))
    return (f"{catalog.actions()[action]['label']} needs {need}, but nothing before "
            f"{inst['label']} makes one")
