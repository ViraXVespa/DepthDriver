#!/usr/bin/env python3
"""Locate the coupled GameRight tooling and name what was found.

GameRight is coupled tooling, never a DepthDriver runtime
dependency (docs/GAMERIGHT.md), so the executable is located,
not imported: $GAMERIGHT_BIN, then `gameright` on PATH, then
the prescribed per-user venv (~/.venvs/gameright), which holds
editable installs of the coupled GameRight checkout. A found
executable is named two ways: the version it reports, and —
when it is a coupled venv's — the coupling stamp naming that
checkout's live HEAD, so a verdict can be read against the
exact tree that produced it.

Split out of tools/baseline_gr_check.py under DD #2023's
file-cap cutback, verbatim; that gate is the standing caller.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import venv_paths  # noqa: E402


def find_gameright() -> str | None:
    """A GameRight executable, or None when none is installed.

    The prescribed venv is the coupled tree's view (see the module
    header): `tools/coupling.py setup` builds it as editable
    installs of the coupled GameRight checkout, so resolving it
    resolves the live tree, not a copy."""
    env = os.environ.get("GAMERIGHT_BIN")
    if env:
        return env
    on_path = shutil.which("gameright")
    if on_path:
        return on_path
    venv = venv_paths.venv_bin(Path.home() / ".venvs" / "gameright", "gameright")
    if venv.is_file():
        return str(venv)
    return None


def coupling_stamp(exe: str) -> str | None:
    """The coupled tree's stamp for a found executable, or None.

    When the executable is a venv's, the venv may carry the coupling
    marker `tools/coupling.py setup` wrote (which partner, where its
    checkout lives). The stamp names that checkout's live HEAD, so a
    verdict can be read against the exact tree that produced it. A
    venv without the marker — a leftover installed copy — earns no
    stamp: it is named by version alone, and `tools/coupling.py
    status` shows the difference."""
    venv = Path(exe).resolve().parent.parent
    marker = venv / "coupling.json"
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        tree = Path(str(data["path"]))
        run = subprocess.run(["git", "-C", str(tree), "rev-parse",
                              "--short", "HEAD"], capture_output=True,
                             text=True, timeout=30)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None
    if run.returncode != 0 or not run.stdout.strip():
        return None
    return f"coupled tree {data.get('partner', '?')} @ {run.stdout.strip()}"


def tooling_version(exe: str) -> str | None:
    """The version an executable reports, or None when it will not say."""
    try:
        run = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+\.\d+\.\d+)", run.stdout or "")
    return m.group(1) if m else None
