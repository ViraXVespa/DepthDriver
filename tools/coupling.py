#!/usr/bin/env python3
# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
"""The coupling tool's entry (tools/coupling.py), kept at this path
because the hooks and the documented commands run it by path.

The tool itself is split into pieces in tools/coupling/ (issue
#1942): this entry loads that package from its directory by file
path, under a private module name, and runs it. Loading by path
keeps the entry working when a reader loads this file by path
under the name "coupling" itself (DepthDriver's coupling tests do),
where a plain `import coupling` would find this entry instead of
the package. The entry re-exports the package's names so such a
reader sees the same module surface as before the split.

This entry's one home is GameRight's tree (DD #3183, retiring
GR #2022's byte-identical hand-carry): DepthDriver's copy of the
entry and the pieces is generated from the coupled GameRight
tree — written by `setup`, refreshed by `advance` when that tree
moves — and is never edited here.
"""
# The flags this entry still accepts, now declared in its pieces
# (named here so the entry keeps naming its own command line):
#   --no-config --partner --partner-path
# The setup verb's install flags (--venv, --current, --no-venv)
# retired with the venv form itself (GR #2924): consumption is
# the path form, stated by the setup and path verbs.
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PKG_NAME = "_coupling_tool"
_PKG_DIR = Path(__file__).resolve().parent / "coupling"

if _PKG_NAME in sys.modules:
    _pkg = sys.modules[_PKG_NAME]
else:
    _spec = importlib.util.spec_from_file_location(
        _PKG_NAME,
        _PKG_DIR / "__init__.py",
        submodule_search_locations=[str(_PKG_DIR)],
    )
    _pkg = importlib.util.module_from_spec(_spec)
    sys.modules[_PKG_NAME] = _pkg
    _spec.loader.exec_module(_pkg)

main = _pkg.main

for _name in dir(_pkg):
    if not _name.startswith("__"):
        globals()[_name] = getattr(_pkg, _name)

if __name__ == "__main__":
    sys.exit(main())
