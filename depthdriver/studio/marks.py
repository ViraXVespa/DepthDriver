"""The marks and the Build list's backend family, split out of
studio/backend.py (#680): the Working / Broken marks in the project's
store — reading them, setting one, deleting a note — the generated
Build list kept in step with them (its text, its write, its page
payload). The Verify screen's pending checks stand in
studio/verify.py, composed into MarksMixin below.

The methods live on MarksMixin and Backend composes it, so the routes
and the practice backend meet exactly where they always did. ApiError
is imported inside the methods that raise it, the way
studio/hardware.py does it: backend imports this module at its top
level, so a module-level import back would be a cycle. The family's
other names come from their true homes — the core build list, the
catalog, and the host's `who`.
"""

from __future__ import annotations

from depthdriver.config.host import who
from depthdriver import shipcatalog as catalog
from depthdriver import buildlist
from depthdriver.studio.verify import VerifyMixin

# What one workflow kind makes, in the words the Verify screen uses (the one
# map lives with the catalog; the studio borrows it from there).
KIND_WORDS = catalog.KIND_WORDS


class MarksMixin(VerifyMixin):
    """The marks and Build list surface of the studio backend, held as
    a mixin so backend.py stays the one façade (Backend, ApiError,
    NotWired) while this surface's methods live in their own module,
    unchanged."""

    def marks(self) -> dict:
        from depthdriver.studio.backend import ApiError
        try:
            return self.status.load()
        except ValueError as exc:
            raise ApiError(500, f"The marks are damaged: {exc}") from None

    def set_mark(self, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        scope, key = str(body.get("scope") or ""), str(body.get("key") or "")
        state = body.get("state") or None
        try:
            row = self.status.mark(scope, key, state=state, note=body.get("note"), by=(body.get("by") or who()))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"scope": scope, "key": key, "row": row, "marks": self.marks()}

    def delete_note(self, body: dict) -> dict:
        from depthdriver.studio.backend import ApiError
        scope, key = str(body.get("scope") or ""), str(body.get("key") or "")
        try:
            row = self.status.delete_note(scope, key, int(body.get("index", -1)))
        except (TypeError, ValueError) as exc:
            raise ApiError(400, str(exc)) from None
        self.write_build()
        return {"scope": scope, "key": key, "row": row, "marks": self.marks()}

    def build_text(self) -> str:
        return buildlist.game_markdown(self.game, self.marks())

    def write_build(self) -> bool:
        """Keep BUILD.md in step with the marks (the practice store writes its own copy under _sim)."""
        return buildlist.write_if_changed(self.layout.build, self.build_text())

    def build(self) -> dict:
        marks = self.marks()
        text = buildlist.game_markdown(self.game, marks)
        on_disk = self.layout.build.read_text(encoding="utf-8") if self.layout.build.is_file() else None
        return {"path": self.rel(self.layout.build), "markdown": text, "current": on_disk == text,
                "marks": marks, **buildlist.game_rows(self.game, marks)}
