"""Setup-side paths into the shipped package (issue #1794)."""
from __future__ import annotations

from depthdriver import PKG_DIR

#: The starter project template `dd init` copies into a new game.
TEMPLATE_DIR = PKG_DIR / "templates" / "project"
