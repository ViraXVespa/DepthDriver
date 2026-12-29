"""Chains of ops: run them, check them, and use them from recipes.

A chain is a list of steps. A step is one of:

    {op: trim, pad: 2}                       an op with its settings (everything but `op` is a setting)
    {preset: edges}                          a named chain from the filter presets (catalog/filters.yaml and the game's
                                             style/filters.yaml)
    {preset: edges, set: {low: 20}}          the same, with a setting changed on every op in it that has that setting

A recipe (``depthdriver/recipes/<type>/<step>.yaml``) may carry:

    ops:      a chain run on the pictures the step's action makes (cleanup, key, fit, snap, ...)
    prepare:  views made before a vision-language review: preset names, or {preset, set, name}, or {name, ops: [...]}
    prepare_original: true   send the original picture as well as the views (default true).
    A review is sent the original and each view as separate images, never as one sheet;
    prepare_for_review returns that list as `send`.

A checklist role in style/checks.yaml may carry ``prepare`` and ``prepare_original`` the same way; a recipe's own
``prepare`` wins over its role's. Nothing here runs a model.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image

from depthdriver import PKG_DIR, yamlio
from depthdriver.imaging import imgio

from . import core
from .core import Context, Op, OpError, OpResult

SHIPPED_PRESETS = PKG_DIR / "catalog" / "filters.yaml"
MAX_DEPTH = 6


# ---------------------------------------------------------------- presets

@lru_cache(maxsize=None)
def shipped_presets() -> dict:
    return dict(yamlio.load(SHIPPED_PRESETS)["presets"])  # type: ignore[index]


def _game_filters(game, problems: list[str] | None = None) -> dict:
    """The game's style/filters.yaml as read.

    Empty when there is none, it is not a mapping, or it could not be read.
    A file that does not parse is named in `problems` when that list is
    given (`dd check`). Preset lookups pass none and fall back to the
    shipped presets (issue #1856).
    """
    path = game.content / "style" / "filters.yaml" if game is not None else None
    if path is None or not path.is_file():
        return {}
    from depthdriver.config.load import _read_content
    held: list[str] = problems if problems is not None else []
    doc = _read_content(path, "style/filters.yaml", held)
    return doc if isinstance(doc, dict) else {}


def game_preset_ids(game) -> list[str]:
    """Ids defined in the game's own style/filters.yaml (they add to or replace the shipped presets)."""
    return list(_game_filters(game).get("presets") or {})


def presets_for(game=None) -> dict:
    """The shipped presets with the game's style/filters.yaml laid over them (same id replaces)."""
    out = copy.deepcopy(shipped_presets())
    out.update(_game_filters(game).get("presets") or {})
    return out


# ---------------------------------------------------------------- expanding and checking

def _is_step(step) -> str | None:
    if not isinstance(step, dict):
        return "a step is a mapping like {op: trim} or {preset: edges}"
    if ("op" in step) == ("preset" in step):
        return "a step has either op or preset"
    return None


def expand(chain: list, presets: dict, ops: dict[str, Op], where: str = "chain", _trail: tuple = (), _start: int = 0) -> list[tuple[Op, dict]]:
    """A chain as a flat list of (op, settings). Presets are unfolded; ``set`` is applied to the ops that have the setting.
    Raises OpError for an unknown op or preset, a preset that includes itself, or a ``set`` no op in the preset takes."""
    if len(_trail) > MAX_DEPTH:
        raise OpError(f"{where}: presets nest too deeply ({' > '.join(_trail)})")
    flat: list[tuple[Op, dict]] = []
    for i, step in enumerate(chain or []):
        at = f"{where}[{i + _start}]"
        bad = _is_step(step)
        if bad:
            raise OpError(f"{at}: {bad}")
        if "op" in step:
            op = ops.get(step["op"])
            if op is None:
                near = ", ".join(sorted(ops)[:8])
                raise OpError(f"{at}: no op called {step['op']!r} (try `dd ops list`; for example {near})")
            flat.append((op, {k: v for k, v in step.items() if k != "op"}))
            continue
        name = step["preset"]
        if name not in presets:
            raise OpError(f"{at}: no filter preset called {name!r} (known: {', '.join(sorted(presets))})")
        if name in _trail:
            raise OpError(f"{at}: preset {name} includes itself ({' > '.join(_trail + (name,))})")
        preset = presets[name]
        if not isinstance(preset, dict):
            raise OpError(f"{at}: filter preset {name!r} should be a mapping with an ops list (check style/filters.yaml)")
        sub = expand(preset.get("ops") or [], presets, ops, f"preset {name}", _trail + (name,))
        override = step.get("set") or {}
        if not isinstance(override, dict):
            raise OpError(f"{at}: set is a mapping of setting names to values")
        extra = set(step) - {"preset", "set", "name"}
        if extra:
            raise OpError(f"{at}: unknown key {sorted(extra)[0]!r} (a preset step takes preset, set, name)")
        for key, value in override.items():
            hits = [(o, s) for o, s in sub if o.param(key) is not None]
            if not hits:
                raise OpError(f"{at}: no op in preset {name} has a setting {key!r}")
            for _o, s in hits:
                s[key] = value
        flat.extend(sub)
    return flat


def validate_chain(chain, presets: dict, ops: dict[str, Op], ctx: Context, where: str = "chain") -> list[str]:
    """Problems in a chain (empty list = fine): unknown ops and presets, unknown or badly typed settings."""
    if not isinstance(chain, list):
        return [f"{where}: should be a list of steps"]
    problems: list[str] = []
    for i, step in enumerate(chain):                     # one step at a time, so every bad step is named
        try:
            flat = expand([step], presets, ops, where, _start=i)
        except OpError as e:
            problems.append(str(e))
            continue
        for op, given in flat:
            try:
                core.settle(op, given, ctx)
            except OpError as e:
                problems.append(f"{where}[{i}]: {e}")
    return problems


# ---------------------------------------------------------------- running

def _as_image(item) -> Image.Image:
    return item if isinstance(item, Image.Image) else imgio.load(item)


def run_op(op: Op, items: list, ctx: Context, given: dict | None = None) -> OpResult:
    """One op over a list of items (pictures, or paths for a file op). A per-picture op runs on each; an op that takes
    `pictures` gets the whole list; a check passes its input on. Returns the combined result."""
    s = core.settle(op, given, ctx)
    out = OpResult()
    data: list[dict] = []
    if op.takes == "none":
        r = core.normalise(op.run(ctx, None, **s))
        results = [r]
    elif op.takes == "pictures":
        r = core.normalise(op.run(ctx, [_as_image(i) for i in items], **s))
        results = [r]
    elif op.takes == "file":
        results = [core.normalise(op.run(ctx, ctx.path(i) if not isinstance(i, Path) else i, **s)) for i in items]
    else:
        results = [core.normalise(op.run(ctx, _as_image(i), **s)) for i in items]
    for src, r in zip(items if op.takes in ("picture", "file") else [None] * len(results), results):
        data.append(r.data)
        out.ok = out.ok and r.ok
        if op.makes == "data" or (not r.items and op.takes in ("picture",) and not r.data):
            out.items.append(src) if src is not None else None
        else:
            out.items.extend(r.items)
    if op.takes in ("pictures", "none") and op.makes == "data":
        out.items = list(items)
    out.data = data[0] if len(data) == 1 else {"each": data}
    return out


@dataclass
class ChainResult:
    items: list = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    ok: bool = True


def run_chain(chain: list, items: list, ctx: Context, presets: dict | None = None, ops: dict[str, Op] | None = None) -> ChainResult:
    """Run a chain over pictures (PIL images or paths). Each step's facts are in `steps`; `ok` is false if any check failed."""
    ops = ops if ops is not None else core.builtin_ops()
    presets = presets if presets is not None else shipped_presets()
    cur = list(items)
    res = ChainResult()
    for op, given in expand(chain, presets, ops):
        r = run_op(op, cur, ctx, given)
        res.steps.append({"op": op.id, "ok": r.ok, "data": r.data, "items": len(r.items)})
        res.ok = res.ok and r.ok
        cur = r.items
    res.items = cur
    return res


# ---------------------------------------------------------------- recipes and reviews

def recipe_chain(game, type_id: str, step: str) -> list:
    """The ops chain of a step's recipe ([] when there is none)."""
    return list((game.recipe(type_id, step) or {}).get("ops") or [])


def apply_recipe(game, type_id: str, step: str, items: list, ops: dict[str, Op] | None = None) -> ChainResult:
    """Run the step's recipe `ops` on the pictures its action just made. With no `ops` the pictures come back unchanged."""
    chain = recipe_chain(game, type_id, step)
    ops = ops if ops is not None else available_ops(game)
    return run_chain(chain, items, Context.for_game(game, type_id), presets_for(game), ops)


def finish_files(game, type_id: str, step: str, paths: list) -> list[str]:
    """Run the step recipe's `ops` on each picture file an action just made, in place
    (issue #3066). Returns the plain-words notes of any check that failed. A chain that
    makes other than one picture from one is refused."""
    chain = recipe_chain(game, type_id, step)
    if not chain:
        return []
    ops, presets, ctx = available_ops(game), presets_for(game), Context.for_game(game, type_id)
    notes: list[str] = []
    for path in map(Path, paths):
        with Image.open(path) as im:
            picture = im.convert("RGBA")
        res = run_chain(chain, [picture], ctx, presets, ops)
        if len(res.items) != 1 or not isinstance(res.items[0], Image.Image):
            raise core.OpError(f"the {type_id}/{step} recipe's ops made {len(res.items)} results from one picture; "
                               "a recipe's ops must hand back one picture")
        notes += [f"{path.name}: the {s['op']} op's check failed" for s in res.steps if not s["ok"]]
        out = res.items[0]
        (out.convert("RGB") if path.suffix.lower() in (".jpg", ".jpeg") else out).save(path)
    return notes


@dataclass
class View:
    name: str
    image: Image.Image
    source: int          # index of the picture it was made from


def resolve_prepare(game, role: str | None = None, type_id: str | None = None, step: str | None = None) -> tuple[list, bool]:
    """(view specs, send the original too) for a review: the step recipe's `prepare`, else the checklist role's, else none."""
    recipe = (game.recipe(type_id, step) if type_id and step else None) or {}
    row = ((game.checks or {}).get("roles") or {}).get(role or recipe.get("role") or "") or {}
    for src in (recipe, row):
        if src.get("prepare"):
            return list(src["prepare"]), bool(src.get("prepare_original", True))
    return [], True


def view_chain(spec) -> tuple[str, list]:
    """(view name, chain) of one `prepare` entry."""
    if isinstance(spec, str):
        return spec, [{"preset": spec}]
    if not isinstance(spec, dict):
        raise OpError("a prepare entry is a preset name or a mapping")
    if "ops" in spec:
        return str(spec.get("name") or "view"), list(spec["ops"])
    if "preset" in spec:
        return str(spec.get("name") or spec["preset"]), [{k: v for k, v in spec.items() if k != "name"}]
    raise OpError("a prepare entry needs preset or ops")


def prepare_views(items: list, specs: list, ctx: Context, presets: dict | None = None, ops: dict[str, Op] | None = None) -> list[View]:
    """Make the filtered views of each picture for a vision-language review: one View per picture per spec."""
    ops = ops if ops is not None else core.builtin_ops()
    presets = presets if presets is not None else shipped_presets()
    views = []
    for spec in specs:
        name, chain = view_chain(spec)
        for i, item in enumerate(items):
            got = run_chain(chain, [item], ctx, presets, ops)
            if got.items:
                views.append(View(name, got.items[0] if isinstance(got.items[0], Image.Image) else _as_image(got.items[0]), i))
    return views


def review_send(originals: list, views: list[View]) -> list[dict]:
    """The images a vision-language review is sent, as separate pictures (never one composed sheet).

    Originals first (name ``original``, or ``original-0`` ... when there is more than one), then each
    filtered view. Each item is ``{name, image, kind, source}``; ``kind`` is ``original`` or ``view``,
    and ``source`` is the index of the picture the view was made from (or the original itself).
    This is the default packing the M4 review actions use.
    """
    send: list[dict] = []
    for i, im in enumerate(originals):
        name = "original" if len(originals) == 1 else f"original-{i}"
        send.append({"name": name, "image": im, "kind": "original", "source": i})
    for v in views:
        send.append({"name": v.name, "image": v.image, "kind": "view", "source": v.source})
    return send


def prepare_for_review(game, items: list, role: str | None = None, type_id: str | None = None, step: str | None = None,
                       ops: dict[str, Op] | None = None) -> dict:
    """What a review step sends to the model: `original` (the pictures, when the settings say so), `views`
    (filtered copies), and `send` (those pictures as a flat list of separate images, originals first).
    This is the call the picture-check actions make before asking a vision-language model anything. The
    images in `send` are not composed into one sheet."""
    specs, original = resolve_prepare(game, role, type_id, step)
    ops = ops if ops is not None else available_ops(game)
    pics = [_as_image(i) for i in items]
    views = prepare_views(pics, specs, Context.for_game(game, type_id), presets_for(game), ops)
    kept = pics if original else []
    return {"original": kept, "views": views, "send": review_send(kept, views)}


# ---------------------------------------------------------------- the ops a game can use

def available_ops(game=None, host: dict | None = None, notes: list | None = None) -> dict[str, Op]:
    """Built-in ops plus any enabled plug-in ops (all off by default; see plugins.py)."""
    from . import plugins
    return plugins.collect(game, host, notes)


def check_recipe(game, key: str, recipe: dict, ops: dict[str, Op] | None = None) -> list[str]:
    """Problems with one recipe's ops chain and prepare list — the per-recipe
    half of check_game, shared with the recipe save path (config.load's
    save_recipe) so a recipe the studio writes is held to exactly the checks
    the loader's audit runs."""
    ops = ops if ops is not None else available_ops(game)
    presets = presets_for(game)
    ctx = Context.for_game(game)
    return (validate_chain(recipe.get("ops") or [], presets, ops, ctx, f"recipes/{key}: ops")
            + _check_prepare(recipe.get("prepare"), presets, ops, ctx, f"recipes/{key}: prepare"))


def check_game(game, ops: dict[str, Op] | None = None) -> list[str]:
    """Problems with every ops chain and prepare list in a game's recipes, checklist roles and filter presets."""
    ops = ops if ops is not None else available_ops(game)
    presets = presets_for(game)
    ctx = Context.for_game(game)
    problems: list[str] = []
    mine = _game_filters(game, problems)
    if mine:
        from depthdriver.config.schema import validate
        problems += validate(mine, "filters", "style/filters.yaml")
    for pid, preset in presets.items():
        if not isinstance(preset, dict):
            problems.append(f"filter preset {pid}: should be a mapping like {{label: ..., ops: [...]}} (style/filters.yaml)")
            continue
        problems += validate_chain(preset.get("ops") or [], presets, ops, ctx, f"filter preset {pid}")
    for key, recipe in game.recipes.items():
        problems += check_recipe(game, key, recipe, ops)
    for rid, role in ((game.checks or {}).get("roles") or {}).items():
        problems += _check_prepare(role.get("prepare"), presets, ops, ctx, f"style/checks.yaml role {rid}: prepare")
    return problems


def _check_prepare(specs: Any, presets: dict, ops: dict[str, Op], ctx: Context, where: str) -> list[str]:
    if specs is None:
        return []
    if not isinstance(specs, list):
        return [f"{where}: should be a list"]
    out = []
    for i, spec in enumerate(specs):
        try:
            _name, chain = view_chain(spec)
        except OpError as e:
            out.append(f"{where}[{i}]: {e}")
            continue
        out += validate_chain(chain, presets, ops, ctx, f"{where}[{i}]")
    return out
