"""The public demo's backend: practice mode's simulation seams over a populated demo store.

The demo (issue #2456) is the real studio site, served by the real backend over a
demo game whose store the population build (tools/build_demo.py) filled with actual
records. DemoBackend is SimBackend with the project's REAL layout: every read and
ordinary write is the real backend's, over that store — the store is the demo's
database, not a snapshot of answers. Two of SimBackend's seams carry over whole:

- job bodies: a page event that submits a job runs the simulated body, so a
  visitor's click makes practice output in the demo store and touches nothing
  real (the simulation route for page events, gated by `dd studio --demo`);
- the canned smoke / bench / hardware answers: the host machine's real ledgers
  and card never reach a public page, the same reason those seams exist in
  practice mode.

What it does NOT inherit is SimBackend's first-open seeding: the store it serves
was populated on purpose, so _setup invents nothing — an empty demo store is the
population's absence, not a cue to make sample subjects.
"""
from __future__ import annotations

import json
from pathlib import Path

from depthdriver.core.store import Layout

from .sim import SimBackend

MARKER = "demo-population.json"
MARKER_SCHEMA = "dd.demo-game/1"


def population_marker(game_root: Path) -> dict | None:
    """The population build's marker in a game folder, parsed — None when the
    folder carries no marker (or a damaged one), which is how `dd studio
    --demo` tells a populated demo game from any other folder."""
    try:
        doc = json.loads((Path(game_root) / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("schema") == MARKER_SCHEMA else None


class DemoBackend(SimBackend):
    """SimBackend's simulation seams over the populated store's real layout."""

    def _layout(self) -> Layout:
        return Layout.real(self.game)

    def _setup(self) -> None:
        # No seed, no SIMULATED.txt in a real store root: the population built
        # this store. write_build keeps the project's Build list current for the
        # /build read, as the real backend's own startup does.
        self.write_build()
