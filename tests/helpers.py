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


# Directories a repo-wide search never descends into: version control, virtual
# environments, caches, and generated output. A wheel build drops copies of the
# sources under build/, and they must never trip a grep test.
GENERATED_DIRS = frozenset({
    ".git", ".venv", "__pycache__", "e2e-shots", "node_modules",
    "build", "dist", ".pytest_cache", "htmlcov", ".mypy_cache", ".tox",
})


def repo_files(root: Path = REPO) -> list[Path]:
    """Every file under the repo root except generated dirs, sorted."""
    out = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in GENERATED_DIRS for part in path.relative_to(root).parts):
            continue
        out.append(path)
    return out


def fresh_game(src: Path = MINIGAME) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="dd-test-"))
    dest = tmp / src.name
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("wip"))
    return dest


def cleanup(path: Path) -> None:
    shutil.rmtree(path.parent, ignore_errors=True)
