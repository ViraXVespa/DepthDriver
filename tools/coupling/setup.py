from __future__ import annotations
import argparse
import json
import subprocess
import sys
from pathlib import Path
from .partners import MARKER, _install_editable, _venv_python, _write_marker, partner_path
from .gitops import _git
from .packages import resolve_packages


def _set_config(root: Path, key: str, value: str) -> None:
    """Set a per-clone config key and verify the read-back. Some
    hosts wrap git and quarantine keys they do not recognise
    (this VM's agent shells are one — the hub repo's PR #170 note): there
    the write reports success and the key is gone. Setup names
    what actually stands instead of claiming the write."""
    _git(root, "config", key, value)
    rc, out = _git(root, "config", key)
    if rc == 0 and out == value:
        print(f"coupling: {key} set to {value}")
    else:
        print(f"coupling: {key}: the write did not stand on this "
              f"host (a git wrapper quarantines it?) — the declared "
              f"defaults carry this clone; see protocol/coupling.md")


def cmd_setup(root: Path, partners: list[dict], args: argparse.Namespace) -> int:
    if not args.no_config:
        _set_config(root, "core.hooksPath", ".githooks")
    for partner in partners:
        name = partner["name"]
        tree = (Path(args.partner_path).expanduser()
                if args.partner_path else partner_path(root, partner))
        if not (tree / ".git").exists():
            tree.parent.mkdir(parents=True, exist_ok=True)
            try:
                run = subprocess.run(
                    ["git", "clone", "--quiet", partner["url"], str(tree)],
                    capture_output=True, text=True, timeout=900)
                ok = run.returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            print(f"coupling: {name}: cloned into {tree}"
                  if ok else f"coupling: {name}: clone into {tree} FAILED")
            if not ok:
                continue
        if not args.no_config:
            _set_config(root, f"coupling.{name}.path", str(tree))
        packages = partner.get("packages") or []
        if not packages or args.no_venv:
            _, head = _git(tree, "rev-parse", "--short", "HEAD")
            print(f"coupling: {name}: partner ready at {tree} ({head})")
            continue
        # The install list is the tree's own derivation, read
        # now that the tree stands located (issue #1004): the
        # declared list is the check, the tree is the source.
        packages, notes = resolve_packages(partner, tree)
        for note in notes:
            print(f"coupling: {name}: {note}")
        if args.current:
            if _install_editable(Path(sys.executable), tree, packages,
                                 no_deps=False):
                print(f"coupling: {name}: editable installs from {tree} "
                      f"in the current interpreter")
            else:
                print(f"coupling: {name}: editable install FAILED")
            continue
        venv = Path(args.venv or partner["venv"]).expanduser()
        python = _venv_python(venv)
        if not python.is_file():
            try:
                run = subprocess.run([sys.executable, "-m", "venv", str(venv)],
                                     capture_output=True, text=True,
                                     timeout=300)
                ok = run.returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            if not ok:
                print(f"coupling: {name}: venv creation at {venv} FAILED")
                continue
        if _install_editable(python, tree, packages, no_deps=False):
            _write_marker(venv, partner, tree, packages)
            _, head = _git(tree, "rev-parse", "--short", "HEAD")
            print(f"coupling: {name}: {venv} now views {tree} ({head}) — "
                  f"editable installs, no copy")
        else:
            print(f"coupling: {name}: editable install into {venv} FAILED")
    return 0


def cmd_status(root: Path, partners: list[dict]) -> int:
    for partner in partners:
        name = partner["name"]
        branch = partner.get("branch", "main")
        tree = partner_path(root, partner)
        if not (tree / ".git").exists():
            print(f"{name}: no checkout at {tree}")
            continue
        _, head = _git(tree, "rev-parse", "--short", "HEAD")
        _git(tree, "fetch", "--quiet", "origin", branch, timeout=120)
        _, remote = _git(tree, "rev-parse", "--short", f"origin/{branch}")
        _, dirty = _git(tree, "status", "--porcelain")
        if head == remote:
            relation = f"at {branch}"
        else:
            rc, count = _git(tree, "rev-list", "--count",
                             f"HEAD..origin/{branch}")
            relation = (f"behind {branch} by {count}" if rc == 0
                        else "diverged")
        print(f"{name}: {tree} — HEAD {head}, origin/{branch} {remote} "
              f"({relation})" + ("; uncommitted work present" if dirty else ""))
        venv = partner.get("venv")
        if venv:
            venv_path = Path(venv).expanduser()
            marker = venv_path / MARKER
            if marker.is_file():
                data = json.loads(marker.read_text(encoding="utf-8"))
                print(f"  venv {venv_path}: coupled to "
                      f"{data.get('path')} at {str(data.get('head'))[:8]}")
            elif _venv_python(venv_path).is_file():
                print(f"  venv {venv_path}: exists but carries no coupling "
                      f"marker — not a coupled install (re-run setup)")
            else:
                print(f"  venv {venv_path}: not created (run setup)")
    return 0
