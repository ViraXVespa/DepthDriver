"""The op model: what an op is, what it is given, how its settings are read, and the registry of ops.

An **op** is a named step that works on pictures (or one file) and is not generative. Built-in ops wrap the image tools;
a game can add its own (see plugins.py, off by default). An op never writes marks: it is marked through the actions
that use it (the action's Working / Broken row), so the Build list needs nothing new.

Run an op with ``run_op``; run a list of them with ``chains.run_chain``. Both take a ``Context`` (the narrow view of the
game an op may use) and settings as plain data, the way a recipe's YAML gives them.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PIL import Image

KINDS = ("int", "float", "bool", "text", "choice", "color", "size", "box", "point", "path", "palette")
TAKES = ("picture", "pictures", "file", "none")  # one picture at a time / the whole list at once / a file path / nothing
MAKES = ("picture", "pictures", "data", "file")  # pictures out / only facts (the pictures pass on unchanged)


class OpError(ValueError):
    """An op was named wrongly or given settings it cannot use. The message says which and why."""


@dataclass(frozen=True)
class Param:
    name: str
    kind: str = "text"
    default: Any = None
    help: str = ""
    choices: tuple = ()
    required: bool = False


@dataclass
class OpResult:
    items: list = field(default_factory=list)  # pictures (PIL images) or paths; what the next op receives
    data: dict = field(default_factory=dict)   # facts: sizes, scores, verdicts
    ok: bool = True                            # false when a check did not pass


@dataclass
class Op:
    id: str
    label: str
    about: str
    group: str
    run: Callable[..., Any]                     # run(ctx, item, **settings): item is one picture, the list of pictures,
                                                # a file path or None, by `takes`; returns what `normalise` accepts
    params: tuple[Param, ...] = ()
    takes: str = "picture"
    makes: str = "picture"
    needs: tuple[str, ...] = ()                 # optional programs or packages: "opencv", "tesseract"
    source: str = "built-in"
    cli: str = ""                               # the matching command, for docs
    version: str = "1.0.0"                      # what a scenario's op pin (id@major) checks against

    def param(self, name: str) -> Param | None:
        return next((p for p in self.params if p.name == name), None)


@dataclass
class Context:
    """What an op may see: where relative paths start, and (when run for a game) the game's sizes and palette. Nothing
    else of the game is handed over, so an op cannot depend on more than this."""
    root: Path = field(default_factory=Path.cwd)
    wip: Path | None = None
    canvas_px: int | None = None
    source_px: int | None = None
    palette: str = ""
    game_name: str = ""

    @classmethod
    def for_game(cls, game, type_id: str | None = None) -> "Context":
        """The context of a game's ops. The palette is the style lock's, read by its one rule
        (`Game.style_for`: the type's palette, then the game's, then the pack's — style-packs.md
        §6.3), so a pack palette or a `[style.types.<id>]` palette reaches every op chain, not
        only the Studio actions that ask `style_for` themselves. Callers that know the subject's
        type pass it; with no type the rule falls back to game, then pack."""
        exp = game.export
        return cls(root=game.root, wip=game.wip, canvas_px=int(exp.get("canvas_px") or 0) or None,
                   source_px=int(exp.get("source_px") or 0) or None, palette=game.style_for(type_id or "")["palette"],
                   game_name=game.name)

    def path(self, value) -> Path:
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else self.root / p

    def size_word(self, word: str) -> tuple[int, int]:
        n = {"canvas": self.canvas_px, "source": self.source_px}.get(word)
        if not n:
            raise OpError(f"size {word!r} needs a game with [export] {word}_px set")
        return (n, n)


# ---------------------------------------------------------------- settings

def _truthy(v) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")


def coerce(op: Op, p: Param, value, ctx: Context):
    """One setting from plain data (YAML or command-line text) to what the op's code takes. Raises OpError naming the setting."""
    from depthdriver.imaging import imgio

    where = f"{op.id}: setting {p.name}"
    try:
        if value is None:
            return None
        if p.kind == "int":
            f = float(value)
            if f != int(f):
                raise ValueError("a whole number")
            return int(f)
        if p.kind == "float":
            return float(value)
        if p.kind == "bool":
            return _truthy(value)
        if p.kind == "choice":
            match = next((c for c in p.choices if str(c) == str(value)), None)
            if match is None:
                raise ValueError("one of " + ", ".join(str(c) for c in p.choices))
            return match
        if p.kind == "color":
            return tuple(imgio.parse_color(value if isinstance(value, str) else ",".join(str(v) for v in value)))
        if p.kind == "size":
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return (int(value), int(value))
            if isinstance(value, (list, tuple)):
                return (int(value[0]), int(value[1]))
            text = str(value).strip().lower()
            if text in ("canvas", "source"):
                return ctx.size_word(text)
            return tuple(imgio.parse_size(text))
        if p.kind in ("box", "point"):
            return value if isinstance(value, str) else ",".join(str(v) for v in value)
        if p.kind == "path":
            return ctx.path(value)
        if p.kind == "palette":
            return value if isinstance(value, str) else list(value)
        return str(value)
    except OpError:
        raise
    except (ValueError, TypeError, IndexError) as e:
        raise OpError(f"{where} should be {e if 'one of' in str(e) or 'whole' in str(e) else p.kind} (got {value!r})") from None


def settle(op: Op, given: dict | None, ctx: Context) -> dict:
    """The op's settings: defaults, then `given` (coerced). Unknown names, bad values and missing required ones are an OpError."""
    given = dict(given or {})
    out: dict = {}
    for p in op.params:
        if p.name in given:
            out[p.name] = coerce(op, p, given.pop(p.name), ctx)
        elif p.required:
            raise OpError(f"{op.id}: setting {p.name} is required")
        else:
            out[p.name] = coerce(op, p, p.default, ctx) if p.default is not None else None
    if given:
        raise OpError(f"{op.id} has no setting {sorted(given)[0]!r}; settings: {', '.join(p.name for p in op.params) or 'none'}")
    return out


# ---------------------------------------------------------------- registry

_BUILTIN: dict[str, Op] = {}


def check_op(op: Op) -> str | None:
    """Why an op breaks the registry's invariants (takes/makes/param kinds), or None when it is well-formed.
    The one validation every admission path shares: register() raises it, the plug-in loader notes it."""
    if op.takes not in TAKES or op.makes not in MAKES:
        return f"takes is one of {TAKES}, makes one of {MAKES}"
    for p in op.params:
        if p.kind not in KINDS:
            return f"setting {p.name} has unknown kind {p.kind}"
    return None


def register(op: Op, into: dict[str, Op] | None = None) -> Op:
    """Add an op. Built-in registration is at import time; a plug-in's ops go into the dict given."""
    bad = check_op(op)
    if bad is not None:
        raise ValueError(f"op {op.id}: {bad}")
    target = _BUILTIN if into is None else into
    if op.id in _BUILTIN or op.id in target:
        raise ValueError(f"op {op.id} is already registered")
    target[op.id] = op
    return op


def builtin_ops() -> dict[str, Op]:
    import importlib
    importlib.import_module("depthdriver.ops.builtin")  # registers the ops on first use
    importlib.import_module("depthdriver.ops.post")     # the clip post operators (issue #2585)
    return dict(_BUILTIN)


def normalise(result) -> OpResult:
    """What an op's function may return -> an OpResult. An Image is one picture; (Image, dict) adds facts; a list is pictures;
    a dict alone is facts (the pictures pass on); a bool-carrying dict key ``fail`` marks a failed check."""
    if isinstance(result, OpResult):
        return result
    if isinstance(result, Image.Image):
        return OpResult([result])
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
        r = normalise(result[0]) if not isinstance(result[0], dict) else OpResult(data=result[0])
        r.data.update(result[1])
        return _failed(r)
    if isinstance(result, list):
        return OpResult(list(result))
    if isinstance(result, dict):
        return _failed(OpResult(data=dict(result)))
    raise TypeError(f"an op returned {type(result).__name__}; return an Image, a list of images, a dict of facts or an OpResult")


def _failed(r: OpResult) -> OpResult:
    if r.data.pop("fail", False):
        r.ok = False
    return r
