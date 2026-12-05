"""Ops from outside DepthDriver: a game's own folder, and installed packages. Both are OFF by default.

An op written by a person is Python code, and it runs inside DepthDriver with the game's permissions. Nothing is
sandboxed (that is a later, opt-in step), so both ways in are explicit and say whose code runs:

  game folder    ``<game>/depthdriver/ops/*.py`` is loaded only when the game's depthdriver.toml has

                     [ops]
                     folder = true

                 The game repo is trusted with the game: turn this on only for a repo whose code you would run.
  packages       a package that registers an entry point in the group ``depthdriver.ops`` is loaded only for the op
                 ids listed in the machine's host file (never in a game repo):

                     [ops]
                     allow = ["my_op_id"]

Each module (or entry point) provides ``OPS``: a list of ``depthdriver.ops.Op``. An op id may not be one a built-in
already uses. A module that fails to load is reported and skipped; it never stops DepthDriver. An op sees only the
``Context`` it is given.
"""
from __future__ import annotations

import importlib.util
from importlib import metadata
from . import core
from .core import Op

GROUP = "depthdriver.ops"


def host_allow(host: dict | None) -> list[str]:
    allow = ((host or {}).get("ops") or {}).get("allow") or []
    return [str(a) for a in allow] if isinstance(allow, list) else []


def folder_enabled(game) -> bool:
    return bool(game is not None and ((game.config.get("ops") or {}).get("folder")))


def _take(ops_list, source: str, found: dict[str, Op], notes: list[str], label: str) -> None:
    if not isinstance(ops_list, (list, tuple)):
        notes.append(f"{label}: OPS should be a list of Op")
        return
    builtin = core.builtin_ops()
    for op in ops_list:
        if not isinstance(op, Op):
            notes.append(f"{label}: OPS holds something that is not an Op ({type(op).__name__})")
            continue
        if op.id in builtin or op.id in found:
            notes.append(f"{label}: op {op.id!r} skipped, the id is already used")
            continue
        op.source = source
        found[op.id] = op


def load_folder(game, notes: list[str]) -> dict[str, Op]:
    found: dict[str, Op] = {}
    folder = game.content / "ops"
    if not folder.is_dir():
        return found
    for path in sorted(folder.glob("*.py")):
        if path.name.startswith("_"):
            continue
        label = f"ops/{path.name}"
        try:
            spec = importlib.util.spec_from_file_location(f"dd_game_ops_{path.stem}", path)
            mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
        except Exception as e:  # a plug-in's own bug must not stop DepthDriver
            notes.append(f"{label}: did not load ({e.__class__.__name__}: {e})")
            continue
        _take(getattr(mod, "OPS", None), f"game folder ({label})", found, notes, label)
    return found


def load_packages(allow: list[str], notes: list[str]) -> dict[str, Op]:
    found: dict[str, Op] = {}
    if not allow:
        return found
    try:
        eps = metadata.entry_points(group=GROUP)
    except TypeError:  # pragma: no cover - older importlib.metadata
        eps = metadata.entry_points().get(GROUP, [])
    for ep in eps:
        if ep.name not in allow:
            notes.append(f"package op {ep.name!r} found but not allowed (add it to [ops] allow in the host file)")
            continue
        try:
            obj = ep.load()
        except Exception as e:
            notes.append(f"package op {ep.name}: did not load ({e.__class__.__name__}: {e})")
            continue
        ops_list = obj() if callable(obj) and not isinstance(obj, Op) else obj
        _take(ops_list if isinstance(ops_list, (list, tuple)) else [ops_list], f"package ({ep.value})", found, notes, f"package op {ep.name}")
    return found


def collect(game=None, host: dict | None = None, notes: list[str] | None = None) -> dict[str, Op]:
    """Built-ins, plus the game folder's ops when the game enables them, plus allowed package ops."""
    notes = notes if notes is not None else []
    ops = core.builtin_ops()
    if folder_enabled(game):
        ops.update(load_folder(game, notes))
    allow = host_allow(host if host is not None else _host())
    ops.update(load_packages(allow, notes))
    return ops


def _host() -> dict | None:
    try:
        from depthdriver.config import host
        return host.load_host()
    except Exception:
        return None
