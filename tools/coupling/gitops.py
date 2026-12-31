# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
import subprocess
import tomllib
from pathlib import Path


DECLARATION = "coupling.toml"


def _git(cwd: Path, *args: str, timeout: int = 60) -> tuple[int, str]:
    try:
        run = subprocess.run(["git", "-C", str(cwd), *args],
                             capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return run.returncode, (run.stdout or "").strip()


def repo_root() -> Path:
    here = Path(__file__).resolve().parent
    rc, out = _git(here, "rev-parse", "--show-toplevel")
    if rc != 0 or not out:
        raise SystemExit("coupling: not inside a git checkout")
    return Path(out)


def declaration(root: Path) -> list[dict]:
    path = root / DECLARATION
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    return list(data.get("partner", []))
