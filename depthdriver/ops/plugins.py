"""Ops from outside DepthDriver: a game's own folder, and installed packages. Both are OFF by default.

An op written by a person is Python code, and it runs inside DepthDriver with the game's permissions. Nothing is
sandboxed. That risk is accepted on the record (issue #974): a sandbox would be a later, opt-in step if it ever
comes, and until then the mitigations below are the standing controls — both ways in are OFF by default and are
enabled only from the machine's host file (never in a game repo), so a cloned repo cannot enable its own code;
package ops load only for the ids the host file lists, and are not even imported otherwise; a module that fails
to load, or whose OPS is not a list of Op, is reported and skipped, and an op id a built-in already uses is
refused. Each control is pinned by the ThirdParty tests in tests/unit/test_ops.py:

  game folder    ``<game>/depthdriver/ops/*.py`` is loaded only when the host file has

                     [ops]
                     folder = true

                 A leftover ``[ops] folder = true`` in the game's depthdriver.toml is ignored; ``dd check`` and
                 ``dd doctor`` say so.
  packages       a package that registers an entry point in the group ``depthdriver.ops`` admits only the op
                 ids listed in the host file (an entry point's name is not an op id; every op it provides
                 that is not listed is skipped with a note):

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
# Printed when a game still has the old switch. A note, not a failed check.
GAME_FOLDER_NOTE = (
    "depthdriver.toml [ops] folder is ignored; set [ops] folder = true in the host file "
    "(~/.config/depthdriver/host.toml, or DD_HOST_FILE) so a cloned repo cannot enable its own code"
)


def host_allow(host: dict | None) -> list[str]:
    allow = ((host or {}).get("ops") or {}).get("allow") or []
    return [str(a) for a in allow] if isinstance(allow, list) else []


def folder_enabled(host: dict | None) -> bool:
    """True when this machine's host file turns on game-folder ops."""
    return bool(((host or {}).get("ops") or {}).get("folder"))


def game_folder_key(game) -> bool:
    """True when the game still has the old, ignored ``[ops] folder`` key."""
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
        bad = core.check_op(op)
        if bad is not None:
            notes.append(f"{label}: op {op.id!r} skipped, {bad}")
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
        try:
            obj = ep.load()
        except Exception as e:
            notes.append(f"package op {ep.name}: did not load ({e.__class__.__name__}: {e})")
            continue
        ops_list = obj() if callable(obj) and not isinstance(obj, Op) else obj
        items = ops_list if isinstance(ops_list, (list, tuple)) else [ops_list]
        kept = []
        for item in items:
            if isinstance(item, Op) and item.id not in allow:
                notes.append(f"package op {ep.name}: op {item.id!r} skipped, not in [ops] allow in the host file")
                continue
            kept.append(item)
        _take(kept, f"package ({ep.value})", found, notes, f"package op {ep.name}")
    return found


def collect(game=None, host: dict | None = None, notes: list[str] | None = None) -> dict[str, Op]:
    """Built-ins, plus the game folder's ops when the host file enables them, plus allowed package ops."""
    notes = notes if notes is not None else []
    cfg = host if host is not None else _host()
    if game_folder_key(game):
        notes.append(GAME_FOLDER_NOTE)
    ops = core.builtin_ops()
    if folder_enabled(cfg) and game is not None:
        ops.update(load_folder(game, notes))
    ops.update(load_packages(host_allow(cfg), notes))
    return ops


def _host() -> dict | None:
    try:
        from depthdriver.config import host
        return host.load_host()
    except Exception:
        return None
