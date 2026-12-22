#!/usr/bin/env python3
"""Run DepthDriver without installing it: `python dd.py studio --simulate` (or `python tools/depthdriver/dd.py ...` from a game)."""
import importlib.util
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("DepthDriver needs Python 3.11 or newer.")

_repo = Path(__file__).resolve().parent
# The checkout wins over a later path entry. When this file itself sits in
# a game root, that insert is the content folder — release_game_shadow
# takes it back off before the import below.
sys.path.insert(0, str(_repo))
_entry = _repo / "depthdriver" / "__main__.py"
_spec = importlib.util.spec_from_file_location("_dd_entry", _entry)
if _spec is not None and _spec.loader is not None:
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    _mod.release_game_shadow()

from depthdriver.cli.main import main  # noqa: E402

sys.exit(main())
