"""Run DepthDriver as a module: `python -m depthdriver`.

`dd` is the entry point. This module is the fallback when `dd` is not
on PATH. A game's content tree is also named `depthdriver/` and has no
`__init__.py`; `python -m` puts the current folder first on `sys.path`,
so from a game's root that folder is imported as a namespace package
and hides the installed one. `release_game_shadow` drops that folder
off the path and loads the real package.
"""
from __future__ import annotations

import sys
from pathlib import Path


def release_game_shadow() -> None:
    """If the current folder is a game, don't let its content tree hide this package.

    The folder is a game when it holds `depthdriver.toml` and a `depthdriver/`
    directory with no `__init__.py` — the content tree `dd init` creates, not
    an install of this package. A checkout of DepthDriver itself has the
    `__init__.py` and is left alone.
    """
    cwd = Path.cwd()
    content = cwd / "depthdriver"
    if not (cwd / "depthdriver.toml").is_file():
        return
    if not content.is_dir() or (content / "__init__.py").is_file():
        return
    resolved = cwd.resolve()
    sys.path[:] = [entry for entry in sys.path if not _is_cwd_entry(entry, resolved)]
    mod = sys.modules.get("depthdriver")
    # Already the real package (it has a file). The content folder is off the path.
    if mod is not None and getattr(mod, "__file__", None):
        return
    if mod is not None:
        # The namespace package is already bound. Drop it so the next import
        # loads the installed package and runs its __init__.
        del sys.modules["depthdriver"]
    import importlib

    importlib.import_module("depthdriver")


def _is_cwd_entry(entry: object, cwd: Path) -> bool:
    if not isinstance(entry, str):
        return False
    try:
        return Path(entry).resolve() == cwd
    except OSError:
        return False


def _run() -> None:
    release_game_shadow()
    from depthdriver.cli.main import main

    sys.exit(main())


if __name__ == "__main__":
    _run()
