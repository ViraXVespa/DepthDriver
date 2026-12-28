"""The unit modules DepthDriver hands to the platform sweep.

`design/platform_cases.yaml` lists them under each case's `tests:`.
GameRight's `gameright prove platform` runs them, and the unit
selection (tools/affected_tests.py) leaves them out.
"""
from __future__ import annotations

import re
from pathlib import Path

DECLARATION = Path(__file__).resolve().parents[1] / "design" / "platform_cases.yaml"
_MODULE = re.compile(r"tests/unit/(test_\w+)\.py")


def held_modules(path: Path = DECLARATION) -> frozenset[str]:
    """The dotted names of the unit modules the platform cases hold."""
    if not path.is_file():
        return frozenset()
    held: set[str] = set()
    listing = False
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        body = line.strip()
        if not body or body.startswith("#"):
            continue
        if body.startswith("tests:"):
            listing = True
        elif not (listing and body.startswith("- ")):
            listing = False
        if listing:
            held.update("tests.unit." + name for name in _MODULE.findall(body))
    return frozenset(held)
