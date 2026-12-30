#!/usr/bin/env python3
# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
"""The coupling between this repo and its coupled partners.

The house pattern (protocol/coupling.md): two repos that consume
each other stop trading installed copies and couple as live trees.
This repo's `coupling.toml` declares its partners; this tool is the
pattern's one moving part (stdlib only, no dependencies of its
own). Its one home is the coupled GameRight tree (DD #3183,
retiring GR #2022's byte-identical hand-carry): every other
coupled tree carries a generated copy of it — written by `setup`
from the coupled GameRight tree, refreshed by `advance` when that
tree moves, marked as generated in its header, and never edited
where it stands generated. A fix to the tool lands in the home
tree through its own doors and reaches the other trees by the
pull, as content:

  setup    the one-time per-clone act: point git at the committed
           hooks, record where each partner checkout lives on this
           machine, clone a partner that is missing, and — for a
           partner this repo consumes tooling from — build the
           prescribed venv as editable installs of the partner
           tree, so the venv is a view on the tree, never a copy.
           The install list is derived from the partner tree's
           own declaration — its root project's pins read through
           the pyprojects that carry them — never from this
           repo's copy of it: the list this repo declares is a
           check the setup reads against the tree, and a
           disagreement is a named line here, at setup, not a
           resolution failure in a later CI (issue #1004).

  advance  what the hooks run on every pull and branch checkout:
           fast-forward each partner checkout to its origin main.
           Guarded by design — a partner that is missing, offline,
           dirty, on another branch, or diverged is named in a
           printed note and left alone. Advance never fails the
           pull that triggered it: this verb always exits 0.

  status   the read: each partner's path, HEAD, relation to its
           origin main, and the consuming venv's state — and,
           where this tree's copy is generated, its drift against
           its source, named.

Nothing here ever pushes, merges a conflict, or touches a partner
with uncommitted work. Advancing is fast-forward only, and only on
the branch the declaration names.
"""
from __future__ import annotations
from .cli import main  # noqa: F401
from .generation import (
    generated_drift,  # noqa: F401
    mark_line,  # noqa: F401
    render_generated,  # noqa: F401
    source_carries_form,  # noqa: F401
    source_partner,  # noqa: F401
    write_generated,  # noqa: F401
)
from .gitops import (
    DECLARATION,  # noqa: F401
    _git,  # noqa: F401
    declaration,  # noqa: F401
    repo_root,  # noqa: F401
)
from .packages import (
    _project_table,  # noqa: F401
    _req_name,  # noqa: F401
    derive_packages,  # noqa: F401
    resolve_packages,  # noqa: F401
)
from .partners import (
    MARKER,  # noqa: F401
    _advance_one,  # noqa: F401
    _install_editable,  # noqa: F401
    _venv_coupled_to,  # noqa: F401
    _venv_python,  # noqa: F401
    _write_marker,  # noqa: F401
    cmd_advance,  # noqa: F401
    partner_path,  # noqa: F401
)
from .setup import (
    _set_config,  # noqa: F401
    cmd_setup,  # noqa: F401
    cmd_status,  # noqa: F401
)

# The helpers above are re-exported too, so the entry's module
# surface stays the one the single file had before the split:
# a reader that loads tools/coupling.py by path (DepthDriver's
# coupling tests read _set_config and _venv_coupled_to) finds
# every name the single file defined (GR #2022).

