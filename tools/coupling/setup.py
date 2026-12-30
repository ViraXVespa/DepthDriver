# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
import argparse
import json
import subprocess
import sys
from pathlib import Path
from .partners import MARKER, _install_editable, _venv_python, _write_marker, partner_path
from .generation import generated_drift, source_carries_form, source_head, source_partner, write_generated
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
    located: dict[str, Path] = {}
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
        located[name] = tree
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
    # The generated tool copy (DD #3183): where this tree's copy
    # is generated from a partner this run located, setup is the
    # act that writes it — from the source tree as it stands now
    # that the partner is cloned or found.
    generated_from = source_partner(root)
    if generated_from is not None and generated_from in located:
        tree = located[generated_from]
        head = source_head(tree)
        if not source_carries_form(tree):
            print(f"coupling: {generated_from}: the source at {tree} "
                  f"({head}) does not yet carry the generated form — "
                  f"this tree's tool copy stands as committed")
        else:
            written = write_generated(root, tree, generated_from)
            if written:
                print(f"coupling: {generated_from}: this tree's coupling "
                      f"tool copy generated from {tree} ({head}) — "
                      f"{len(written)} file(s) written")
            else:
                print(f"coupling: {generated_from}: this tree's coupling "
                      f"tool copy already current with {tree} ({head})")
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
    # The generated copy's drift (DD #3183): read against the
    # source tree as it stands, and named — a copy standing
    # behind its source is a stated standing, never a silent one.
    generated_from = source_partner(root)
    if generated_from is not None:
        declared = next((p for p in partners
                         if p.get("name") == generated_from), None)
        tree = partner_path(root, declared) if declared else None
        if tree is None or not (tree / ".git").exists():
            print(f"coupling tool: this tree's copy is generated "
                  f"from {generated_from}, whose checkout does not "
                  f"stand here — its currency cannot be read")
        elif not source_carries_form(tree):
            print(f"coupling tool: this tree's copy is generated "
                  f"from {generated_from}, whose source at {tree} "
                  f"does not yet carry the generated form — the "
                  f"copy's currency cannot be read against it")
        else:
            drift = generated_drift(root, tree, generated_from)
            head = source_head(tree)
            if drift:
                print(f"coupling tool: the generated copy stands "
                      f"BEHIND {generated_from}'s source ({head}) — "
                      f"{len(drift)} file(s) differ: "
                      f"{', '.join(drift)}; re-run setup to "
                      f"regenerate it")
            else:
                print(f"coupling tool: the generated copy stands "
                      f"current with {generated_from}'s source "
                      f"({head})")
    return 0
