"""One answer to "where does a venv keep its executables" (issues
#1838/#1851): `bin/<name>` on POSIX, `Scripts/<name>.exe` on Windows.
Every tool that builds a path into a venv asks here, so the platform
rule lives once instead of being re-derived — or forgotten — per tool.
"""
from __future__ import annotations

import os
from pathlib import Path


def _is_nt() -> bool:
    return os.name == "nt"


def venv_bin(venv: Path, name: str) -> Path:
    if _is_nt():
        return venv / "Scripts" / f"{name}.exe"
    return venv / "bin" / name
