"""Find the project a command works on.

Order: --project PATH (its --game alias stands), then the DD_PROJECT env var, then DD_GAME,
then walking up from the current folder to the first depthdriver.toml, then the git
superproject when DepthDriver is mounted as a submodule.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from depthdriver import CONFIG_NAME, REPO_DIR


class GameNotFound(Exception):
    pass


def _has_config(folder: Path) -> bool:
    return (folder / CONFIG_NAME).is_file()


def _as_game(path: Path, how: str) -> Path:
    path = path.expanduser().resolve()
    if path.is_file() and path.name == CONFIG_NAME:
        path = path.parent
    if not _has_config(path):
        raise GameNotFound(f"{how} points at {path}, which has no {CONFIG_NAME} — not a "
                           f"DepthDriver store. Start one there with: dd init {path}")
    return path


def _walk_up(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if _has_config(folder):
            return folder
    return None


def _superproject(repo: Path) -> Path | None:
    try:
        out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-superproject-working-tree"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    top = out.stdout.strip()
    if out.returncode == 0 and top and _has_config(Path(top)):
        return Path(top)
    return None


def find_game(explicit: str | os.PathLike | None = None, cwd: Path | None = None, env: dict | None = None) -> tuple[Path, str]:
    """(game root, how it was found)."""
    env = os.environ if env is None else env
    if explicit:
        return _as_game(Path(explicit), "--project"), "--project"
    if env.get("DD_PROJECT"):
        return _as_game(Path(env["DD_PROJECT"]), "DD_PROJECT"), "DD_PROJECT"
    if env.get("DD_GAME"):
        return _as_game(Path(env["DD_GAME"]), "DD_GAME"), "DD_GAME"
    found = _walk_up((cwd or Path.cwd()).resolve())
    if found:
        return found, "current folder"
    sup = _superproject(REPO_DIR)
    if sup:
        return sup, "submodule parent"
    raise GameNotFound(
        f"No {CONFIG_NAME} found. Run this from inside a project folder, pass --project PATH, "
        f"or start one with: dd init PATH")
