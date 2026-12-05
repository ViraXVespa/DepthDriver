"""Shared test helpers: a fresh copy of the tiny fake game for each test."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MINIGAME = REPO / "tests" / "fixtures" / "minigame"
os.environ.setdefault("DD_SIM_DELAY", "0")
# Isolate tests from this machine's host file (marks record [me] name from it).
os.environ.setdefault("DD_HOST_FILE", str(REPO / ".depthdriver-no-host.toml"))


def fresh_game(src: Path = MINIGAME) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="dd-test-"))
    dest = tmp / src.name
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("wip"))
    return dest


def cleanup(path: Path) -> None:
    shutil.rmtree(path.parent, ignore_errors=True)
