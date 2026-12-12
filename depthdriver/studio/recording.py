"""Who is recording, split out of studio/backend.py (#680): the
setter behind POST /me — the person's name, written into the host
file's [me] name through the shared writer, so the studio, the CLI
and the MCP server all read the same name.

The method lives on RecordingMixin and Backend composes it, so the
route meets it exactly where it always did. ApiError is imported
inside the method, the way studio/hardware.py does it: backend
imports this module at its top level, so a module-level import back
would be a cycle. who is imported inside the method too, read
through the backend module, where the studio's tests patch it. The
host file's path, reader and writer come from
depthdriver.config.host, their true home — backend.py's import of
host_path and update_host went with the move, since this section was
their only reader there; load_host and who stay imported in
backend.py for their other readers.
"""

from __future__ import annotations

from depthdriver.config.host import host_path, load_host, update_host


class RecordingMixin:
    """The recording surface of the studio backend, held as a mixin so
    backend.py stays the one façade (Backend, ApiError, NotWired)
    while this surface's method lives in its own module, unchanged."""

    def set_me(self, body: dict) -> dict:
        """Record the person's name in the host file's [me] name, through the
        shared writer (`host.update_host`, the one `dd setup` uses), so the
        studio, the CLI and the MCP server all read the same name. The studio
        asks for this at the first action that would otherwise record a mark,
        note or report with no name on it — never silently."""
        from depthdriver.studio.backend import ApiError, who

        name = str(body.get("name") or "").strip()
        if not name:
            raise ApiError(400, "A name is needed — even a short one will do.")
        if len(name) > 60:
            raise ApiError(400, "That name is too long — 60 characters at most.")
        update_host(host_path(), {("me", "name"): name})
        self.host = load_host()
        return {"me": who(self.host)}
