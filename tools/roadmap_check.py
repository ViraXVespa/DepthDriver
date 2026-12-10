#!/usr/bin/env python3
"""The roadmap gate: design/roadmap.yaml is sound and its renders are fresh.

The roadmap's source of truth is `design/roadmap.yaml` (GameRight's
roadmap system, adopted in issue #587). The check that guards it is the
tooling's own: `gameright doc roadmap check` validates the source and
fails when the generated surfaces (the root ROADMAP.md, the README
progress block, roadmap-badge.json) are stale against it. This wrapper
finds the pinned install and runs that check against this repo; it
replaces the retired `dd build-list --roadmap --check` gate, which
guarded the old spec.yaml-generated docs/ROADMAP.md (issue #588).

GameRight is installed tooling, never a DepthDriver runtime dependency
(docs/GAMERIGHT.md), so the executable is located, not imported:
`$GAMERIGHT_BIN`, then `gameright` on PATH, then the prescribed
per-user venv (`~/.venvs/gameright`). The gate only judges with the
PINNED version (tools/requirements-gameright.txt): a different
version's check could read the source by another version's rules, so
finding the wrong version is reported like finding none. When no
pinned install is found the gate says so in plain words and passes —
a machine without the tooling cannot judge freshness.

CI is the one place that pass is not allowed. The workflows install
the pin into the prescribed venv and set `ROADMAP_CHECK_REQUIRED=1`
on the check steps; with that flag set, "cannot run here" — no
install, or an install that is not the pin — is a failure, not a
pass, so a green CI check run means this gate actually ran
(issue #996: until that wiring landed, the jobs running
`tools/check_pr.py` never installed the pin, and the gate's green on
every push and nightly examined nothing).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PIN_FILE = REPO / "tools" / "requirements-gameright.txt"
REQUIRED_ENV = "ROADMAP_CHECK_REQUIRED"


def required() -> bool:
    """Whether this run must judge. CI sets ROADMAP_CHECK_REQUIRED on
    the check steps: there, a gate that cannot run has failed, not
    passed — the vacuous green is the one verdict CI may not issue."""
    return os.environ.get(REQUIRED_ENV, "").strip().lower() not in ("", "0", "false", "no")


def find_gameright() -> str | None:
    """A GameRight executable, or None when none is installed."""
    env = os.environ.get("GAMERIGHT_BIN")
    if env:
        return env
    on_path = shutil.which("gameright")
    if on_path:
        return on_path
    venv = Path.home() / ".venvs" / "gameright" / "bin" / "gameright"
    if venv.is_file():
        return str(venv)
    return None


def pinned_version() -> str | None:
    """The version the repo pins, read from the pin file's wheel names."""
    if not PIN_FILE.is_file():
        return None
    m = re.search(r"gameright_core-(\d+\.\d+\.\d+)-", PIN_FILE.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def tooling_version(exe: str) -> str | None:
    """The version an executable reports, or None when it will not say."""
    try:
        run = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+\.\d+\.\d+)", run.stdout or "")
    return m.group(1) if m else None


def main() -> int:
    exe = find_gameright()
    if exe is None:
        if required():
            print("roadmap_check: GameRight tooling is not installed on this machine, and "
                  f"{REQUIRED_ENV} is set, so the roadmap gate must run here — a gate that "
                  "cannot run has failed, not passed. Install the pin (docs/GAMERIGHT.md).")
            return 1
        print("roadmap_check: GameRight tooling is not installed on this machine, so the "
              "roadmap gate cannot run here. Install the pin (docs/GAMERIGHT.md) to run "
              "it locally; CI installs it and runs this gate there.")
        return 0
    pin, found = pinned_version(), tooling_version(exe)
    if pin is not None and found != pin:
        if required():
            print(f"roadmap_check: found GameRight {found or 'of an unknown version'} at {exe}, "
                  f"but this repo pins {pin} — the gate only judges with the pinned tooling, "
                  f"and {REQUIRED_ENV} is set, so a gate that cannot run has failed, not "
                  "passed. Install the pin (docs/GAMERIGHT.md).")
            return 1
        print(f"roadmap_check: found GameRight {found or 'of an unknown version'} at {exe}, "
              f"but this repo pins {pin} — the gate only judges with the pinned tooling, "
              "so it cannot run here. Install the pin (docs/GAMERIGHT.md) to run it "
              "locally; CI installs it and runs this gate there.")
        return 0
    run = subprocess.run([exe, "doc", "roadmap", "check", "--root", str(REPO)])
    if run.returncode:
        print("roadmap_check: the roadmap source or its renders are stale — "
              "`gameright doc roadmap check` above says which; fix the source through "
              "`gameright doc roadmap` and re-render with `gameright doc roadmap render`.")
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
