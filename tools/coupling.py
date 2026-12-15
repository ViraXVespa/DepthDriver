#!/usr/bin/env python3
"""The coupling between this repo and its coupled partners.

The house pattern (protocol/coupling.md): two repos that consume
each other stop trading installed copies and couple as live trees.
This repo's `coupling.toml` declares its partners; this tool is the
pattern's one moving part, carried identically by every coupled
repo (stdlib only, no dependencies of its own):

  setup    the one-time per-clone act: point git at the committed
           hooks, record where each partner checkout lives on this
           machine, clone a partner that is missing, and — for a
           partner this repo consumes tooling from — build the
           prescribed venv as editable installs of the partner
           tree, so the venv is a view on the tree, never a copy.

  advance  what the hooks run on every pull and branch checkout:
           fast-forward each partner checkout to its origin main.
           Guarded by design — a partner that is missing, offline,
           dirty, on another branch, or diverged is named in a
           printed note and left alone. Advance never fails the
           pull that triggered it: this verb always exits 0.

  status   the read: each partner's path, HEAD, relation to its
           origin main, and the consuming venv's state.

Nothing here ever pushes, merges a conflict, or touches a partner
with uncommitted work. Advancing is fast-forward only, and only on
the branch the declaration names.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

DECLARATION = "coupling.toml"
MARKER = "coupling.json"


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


def _write_marker(venv: Path, partner: dict, tree: Path) -> None:
    rc, head = _git(tree, "rev-parse", "HEAD")
    marker = {"partner": partner["name"], "path": str(tree),
              "head": head if rc == 0 else None,
              "packages": list(partner.get("packages", []))}
    (venv / MARKER).write_text(json.dumps(marker, indent=2) + "\n",
                               encoding="utf-8")


# --- advance ---------------------------------------------------------------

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
                _write_marker(venv_path, partner, tree)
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


# --- setup -----------------------------------------------------------------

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
            _write_marker(venv, partner, tree)
            _, head = _git(tree, "rev-parse", "--short", "HEAD")
            print(f"coupling: {name}: {venv} now views {tree} ({head}) — "
                  f"editable installs, no copy")
        else:
            print(f"coupling: {name}: editable install into {venv} FAILED")
    return 0


# --- status ----------------------------------------------------------------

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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="The coupled-partner tool (protocol/coupling.md).")
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("advance", help="fast-forward each partner to its "
                                   "origin main (the hooks' verb; "
                                   "always exits 0)")
    sp = sub.add_parser("setup", help="the one-time per-clone setup")
    sp.add_argument("--partner-path", default=None,
                    help="where the (first) partner checkout lives "
                         "(default: git config, else the declared sibling)")
    sp.add_argument("--venv", default=None,
                    help="the consuming venv (default: the declared one)")
    sp.add_argument("--current", action="store_true",
                    help="install the partner's packages editable into "
                         "the current interpreter instead of a venv "
                         "(the CI form)")
    sp.add_argument("--no-venv", action="store_true",
                    help="hooks and config only; skip the venv")
    sp.add_argument("--no-config", action="store_true",
                    help="skip this clone's git config (the CI form)")
    sub.add_parser("status", help="name each partner's state")
    args = ap.parse_args(argv)
    root = repo_root()
    partners = declaration(root)
    if not partners:
        print("coupling: no partners declared in coupling.toml")
        return 0 if args.verb == "advance" else 1
    if args.verb == "advance":
        return cmd_advance(root, partners)
    if args.verb == "setup":
        return cmd_setup(root, partners, args)
    return cmd_status(root, partners)


if __name__ == "__main__":
    raise SystemExit(main())
