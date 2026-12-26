"""The backend's path surface, split out of studio/backend.py (#680):
the wip folder, a store path made game-relative for the page, the
hidden-name check, and resolve_file — the door every file the page
may read comes through, confined to the scratch, export and subject
folders.

The methods live on PathsMixin and Backend composes it, so callers
meet them exactly where they always did. ApiError is imported inside
resolve_file, the way studio/hardware.py does it: backend imports
this module at its top level, so a module-level import back would be
a cycle.
"""

from __future__ import annotations

from pathlib import Path


class PathsMixin:
    """The paths surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's methods live in their own module, unchanged."""

    def wip(self) -> Path:
        return self.layout.wip

    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root.resolve()).as_posix()

    def hidden(self, name: str) -> bool:
        return self.game.hidden(name)

    def resolve_file(self, rel: str) -> Path:
        """A project-relative path the page may read: scratch, export and subject files only."""
        from depthdriver.studio.backend import ApiError

        if not rel or rel.startswith(("/", "\\")) or ".." in Path(rel).parts:
            raise ApiError(400, "bad path")
        if self.hidden(Path(rel).name):
            raise ApiError(404, "not presented")
        path = (self.root / rel).resolve()
        for base in (self.layout.wip, self.layout.export, self.layout.subjects):
            base = base.resolve()
            if path.is_file() and (base == path.parent or base in path.parents):
                return path
        raise ApiError(404, f"no file {rel}")
