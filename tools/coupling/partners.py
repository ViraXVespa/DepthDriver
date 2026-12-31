# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
from pathlib import Path
from .gitops import _git
from .generation import source_carries_form, source_partner, write_generated


def partner_path(root: Path, partner: dict) -> Path:
    """Where this machine keeps the partner checkout: the clone's
    own git config when setup recorded one, else the declared
    default — the sibling directory beside this checkout."""
    rc, out = _git(root, "config", f"coupling.{partner['name']}.path")
    if rc == 0 and out:
        return Path(out).expanduser()
    return root.parent / partner["dir"]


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
    # The generated tool copy's refresh (DD #3183): where this
    # tree's tool copy is generated from the partner that just
    # advanced, the copy is refreshed from the advanced tree in
    # the same act — the pull that moved the source is the pull
    # that refreshes the copy standing in its name. This is the
    # tool copy's refresh, not a consumption refresh: the note
    # below states the consumption form, which stands untouched.
    if source_partner(root) == name and source_carries_form(tree):
        written = write_generated(root, tree, name)
        if written:
            print(f"coupling: {name}: the generated coupling tool "
                  f"copy refreshed from the advanced tree "
                  f"({len(written)} file(s))")
    # No refresh follows the advance (GR #2924): consumption is
    # the path form — a consumer reads the tree as it stands at
    # invocation, so a tree that moved is consumed moved, with
    # no install standing between to restate. The retired form
    # refreshed a prescribed venv's editable installs here; the
    # venv and its marker machinery are retired whole.


def cmd_advance(root: Path, partners: list[dict]) -> int:
    for partner in partners:
        try:
            _advance_one(root, partner)
        except Exception as exc:  # a hook verb never fails its pull
            print(f"coupling: {partner.get('name', '?')}: {exc} — "
                  f"the pull is unaffected")
    return 0
