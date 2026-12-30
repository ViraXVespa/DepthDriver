# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
import json
import os
import subprocess
from pathlib import Path
from .gitops import _git
from .generation import source_carries_form, source_partner, write_generated


MARKER = "coupling.json"


def partner_path(root: Path, partner: dict) -> Path:
    """Where this machine keeps the partner checkout: the clone's
    own git config when setup recorded one, else the declared
    default — the sibling directory beside this checkout."""
    rc, out = _git(root, "config", f"coupling.{partner['name']}.path")
    if rc == 0 and out:
        return Path(out).expanduser()
    return root.parent / partner["dir"]


def _venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def _install_editable(python: Path, tree: Path, packages: list[str],
                      no_deps: bool) -> bool:
    args = [str(python), "-m", "pip", "install"]
    if no_deps:
        args.append("--no-deps")
    for pkg in packages:
        args += ["-e", str(tree / pkg)]
    try:
        run = subprocess.run(args, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        return False
    return run.returncode == 0


def _venv_coupled_to(venv: Path, tree: Path) -> bool:
    """Whether the venv's coupling marker names this tree — the
    only venv an advance may refresh."""
    marker = venv / MARKER
    if not marker.is_file():
        return False
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        return Path(str(data.get("path", ""))).resolve() == tree.resolve()
    except (OSError, ValueError):
        return False


def _write_marker(venv: Path, partner: dict, tree: Path,
                  packages: list[str]) -> None:
    rc, head = _git(tree, "rev-parse", "HEAD")
    marker = {"partner": partner["name"], "path": str(tree),
              "head": head if rc == 0 else None,
              "packages": list(packages)}
    (venv / MARKER).write_text(json.dumps(marker, indent=2) + "\n",
                               encoding="utf-8")


def _advance_one(root: Path, partner: dict) -> None:
    name = partner["name"]
    branch = partner.get("branch", "main")
    tree = partner_path(root, partner)
    if not (tree / ".git").exists():
        print(f"coupling: {name}: no checkout at {tree} — run "
              f"tools/coupling.py setup; the pull is unaffected")
        return
    rc, current = _git(tree, "branch", "--show-current")
    if rc != 0 or current != branch:
        print(f"coupling: {name}: checkout is on "
              f"{current or 'a detached HEAD'}, not {branch} — left alone")
        return
    rc, dirty = _git(tree, "status", "--porcelain")
    if rc != 0 or dirty:
        print(f"coupling: {name}: checkout has uncommitted work — left alone")
        return
    rc, _ = _git(tree, "fetch", "--quiet", "origin", branch, timeout=120)
    if rc != 0:
        print(f"coupling: {name}: fetch failed (offline?) — left at its "
              f"current HEAD; the pull is unaffected")
        return
    _, head = _git(tree, "rev-parse", "HEAD")
    _, remote = _git(tree, "rev-parse", f"origin/{branch}")
    if head == remote:
        print(f"coupling: {name}: already at {branch} ({head[:8]})")
        return
    rc, _ = _git(tree, "merge-base", "--is-ancestor", "HEAD", f"origin/{branch}")
    if rc != 0:
        print(f"coupling: {name}: checkout has commits {branch} does not — "
              f"diverged, left alone")
        return
    rc, _ = _git(tree, "merge", "--ff-only", f"origin/{branch}")
    if rc != 0:
        print(f"coupling: {name}: fast-forward refused — left alone")
        return
    print(f"coupling: {name}: advanced {head[:8]}..{remote[:8]} "
          f"to {branch}")
    # Generated-copy refresh (DD #3183): where this tree's tool
    # copy is generated from the partner that just advanced, the
    # copy is refreshed from the advanced tree in the same act —
    # the pull that moved the source is the pull that refreshes
    # the copy standing in its name.
    if source_partner(root) == name and source_carries_form(tree):
        written = write_generated(root, tree, name)
        if written:
            print(f"coupling: {name}: the generated coupling tool "
                  f"copy refreshed from the advanced tree "
                  f"({len(written)} file(s))")
    # Consumption refresh: when this repo consumes the partner, the
    # prescribed venv's editable installs are the tree — but their
    # dist metadata (the version the gates name) is written at
    # install time, so a tree that moved gets its metadata
    # refreshed. Only a venv coupled to THIS tree is refreshed: a
    # venv coupled to another checkout of the partner (a scratch
    # setup, another desk's tree) is not this advance's business.
    # --no-deps: a partner change that alters the dependency set
    # itself is a setup re-run, not an advance.
    packages = partner.get("packages") or []
    venv = partner.get("venv")
    if packages and venv:
        venv_path = Path(venv).expanduser()
        python = _venv_python(venv_path)
        if python.is_file() and _venv_coupled_to(venv_path, tree):
            if _install_editable(python, tree, packages, no_deps=True):
                _write_marker(venv_path, partner, tree, packages)
            else:
                print(f"coupling: {name}: the tree advanced but the "
                      f"venv's metadata refresh failed — re-run "
                      f"tools/coupling.py setup")


def cmd_advance(root: Path, partners: list[dict]) -> int:
    for partner in partners:
        try:
            _advance_one(root, partner)
        except Exception as exc:  # a hook verb never fails its pull
            print(f"coupling: {partner.get('name', '?')}: {exc} — "
                  f"the pull is unaffected")
    return 0
