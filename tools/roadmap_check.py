#!/usr/bin/env python3
"""The roadmap gate: design/roadmap.yaml stands in its form.

The roadmap's source of truth is `design/roadmap.yaml` (GameRight's
roadmap system, adopted in issue #587). The check that guards it is the
tooling's own: `gameright doc roadmap check` validates the source and
judges it alone. The renders (the root ROADMAP.md, the README progress
block, roadmap-badge.json) are not judged here and are not owed in the
tree: since the publish form landed (issue #2937, on GameRight's
removal build, GR #2027) they render at the Pages publish from the
landed tree and stand unversioned where a materialization stands —
a missing render in a tree is the publish's input, not a change's
defect, and the check names it so. This wrapper finds the installed
tooling and runs that check against this repo; it replaces the retired
`dd build-list --roadmap --check` gate, which guarded the old
spec.yaml-generated docs/ROADMAP.md (issue #588).

GameRight is coupled tooling, never a DepthDriver runtime dependency
(docs/GAMERIGHT.md), so the executable is located, not imported:
`$GAMERIGHT_BIN`, then `gameright` on PATH, then the prescribed
per-user venv (`~/.venvs/gameright`). That venv is not an installed
copy: it holds editable installs of the coupled GameRight checkout
(the house coupling pattern, protocol/coupling.md — made by
`tools/coupling.py setup`), so the gate judges with the live tree,
and names that tree's version in its output plus, when the venv
carries its coupling marker, the tree's HEAD — every verdict carries
the tooling that produced it. An install whose version cannot be
named is reported like finding none: a verdict that cannot name its
tooling is the old pin's disease in a new shape (the stale index
edge of issue #586, answered by naming, not by pinning). When no
nameable install is found the gate says so in plain words and
passes — a machine without the tooling cannot judge the source.

CI is the one place that pass is not allowed. The workflows install
the tooling into the prescribed venv and set
`ROADMAP_CHECK_REQUIRED=1` on the check steps; with that flag set,
"cannot run here" — no install, or an install whose version cannot
be named — is a failure, not a pass, so a green CI check run means
this gate actually ran (issue #996: until that wiring landed, the
jobs running `tools/check_pr.py` never installed the tooling, and
the gate's green on every push and nightly examined nothing).

One clean result is not a pass. When the check exits 0 but says the
whole roadmap is UNMEASURED because a cited issue could not be read,
the derivation was compared to stored status and a closed issue never
reaches the published block (issue #956). The gate fails it and names
the fix: keep the item's stored status by hand (the purge's
unmeasured items, issue #1310) so the other items derive. An offline
run — no `gh`, no network — says the derivation was not run for that
reason and does not match, so a machine without the board still
passes the way it always has.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import roadmap_board  # noqa: E402
import venv_paths  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
REQUIRED_ENV = "ROADMAP_CHECK_REQUIRED"


def required() -> bool:
    """Whether this run must judge. CI sets ROADMAP_CHECK_REQUIRED on
    the check steps: there, a gate that cannot run has failed, not
    passed — the vacuous green is the one verdict CI may not issue."""
    return os.environ.get(REQUIRED_ENV, "").strip().lower() not in ("", "0", "false", "no")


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


def derivation_blanked(output: str) -> bool:
    """Whether a clean check left the whole roadmap UNMEASURED
    because a cited issue could not be read (issue #956).

    The check then exits 0 and compares against stored status, so
    the published block can show work as not done while the board
    says it is closed. An offline run names a different reason and
    does not match.
    """
    return "state NOT derived" in output and "could not be read" in output


def main() -> int:
    exe = find_gameright()
    if exe is None:
        if required():
            print("roadmap_check: GameRight tooling is not installed on this machine, and "
                  f"{REQUIRED_ENV} is set, so the roadmap gate must run here — a gate that "
                  "cannot run has failed, not passed. Install the tooling (docs/GAMERIGHT.md).")
            return 1
        print("roadmap_check: GameRight tooling is not installed on this machine, so the "
              "roadmap gate cannot run here. Install the tooling (docs/GAMERIGHT.md) to run "
              "it locally; CI installs it and runs this gate there.")
        return 0
    found = tooling_version(exe)
    if found is None:
        if required():
            print(f"roadmap_check: found GameRight at {exe}, but its version cannot be "
                  f"named — the gate only judges with tooling whose version it can name, "
                  f"and {REQUIRED_ENV} is set, so a gate that cannot run has failed, not "
                  "passed. Reinstall the tooling (docs/GAMERIGHT.md).")
            return 1
        print(f"roadmap_check: found GameRight at {exe}, but its version cannot be "
              "named — the gate only judges with tooling whose version it can name, "
              "so it cannot run here. Reinstall the tooling (docs/GAMERIGHT.md) to run "
              "it locally; CI installs it and runs this gate there.")
        return 0
    stamp = coupling_stamp(exe)
    print(f"roadmap_check: judging with GameRight {found} at {exe}"
          + (f" — {stamp}" if stamp else "")
          + " (docs/GAMERIGHT.md).", flush=True)
    with tempfile.TemporaryDirectory(prefix="dd-roadmap-") as tmp:
        run = roadmap_board.check(
            tmp, [exe, "doc", "roadmap", "check", "--root", str(REPO)])
    sys.stdout.write(run.stdout or "")
    sys.stderr.write(run.stderr or "")
    if not run.returncode:
        if derivation_blanked(run.stdout or ""):
            print("roadmap_check: the check left the whole roadmap UNMEASURED "
                  "because a cited issue could not be read (issue #956). The "
                  "published block then agrees with stored status, so a closed "
                  "issue never reaches it. Keep that item's stored status by "
                  "hand (the purge's unmeasured items, issue #1310) so the "
                  "other items derive from the board.")
            return 1
        return 0
    print("roadmap_check: the roadmap source does not stand in its form — "
          "`gameright doc roadmap check` above says which; fix the source through "
          "`gameright doc roadmap`. The renders are the publish's act and are "
          "not owed in this tree.")
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
